#!/usr/bin/env python3
"""Collect Stellive song data from YouTube and write data/songs.json.

Two stages, both cache-friendly:
  collect  -> .cache/videos.json   (channel + upload metadata, descriptions)
  build    -> data/songs.json      (classification + timestamp parsing)

Only channels/playlistItems/videos/commentThreads are used (no search.list),
so a full run stays inside the free 10,000 unit daily quota.
"""

import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

API = "https://www.googleapis.com/youtube/v3/"
KEY = os.environ.get("YOUTUBE_API_KEY", "").strip()
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, ".cache")
DATA = os.path.join(ROOT, "data")

MAX_UNITS = int(os.environ.get("MAX_UNITS", "5000"))
COMMENT_BUDGET = int(os.environ.get("COMMENT_BUDGET", "1200"))

# (channel_id, member, source)
CHANNELS = [
    ("UCIVFv8AiQLqM9oLHTixrNYw", "강지", "main"),
    ("UC7-m6jQLinZQWIbwm9W-1iw", "리제", "main"),
    ("UClbYIn9LDbbFZ9w2shX3K0g", "유니", "main"),
    ("UC1afpiIuBDcjYlmruAa0HiA", "히나", "main"),
    ("UCQmcltnre6aG9SkDRYZqFIg", "린", "main"),
    ("UC2b4WRE5BZ6SIUWBeJU8rwg", "공식", "main"),
    ("UCAHVQ44O81aehLWfy9O6Elw", "타비", "main"),
    ("UCYxLMfeX1CbMBll9MsGlzmw", "시부키", "main"),
    ("UCj0c1jUr91dTetIQP2pFeLA", "리코", "main"),
    ("UCcA21_PzN1EhNe7xS4MJGsQ", "나나", "main"),
    ("UCGSt1yNG5l-jpYRLpJ5oNtA", "메리", "main"),
    ("UC_eeSpMBz8PG4ssdBPnP07g", "마시로", "main"),
    ("UC0YQnenKBCu5sGb7H61n6HA", "후야", "main"),
    ("UCHAr9pWGS30akL4MQCQT4uQ", "히요리", "main"),
    ("UClcSEuDF_g_6g4snw_nAavw", "토아", "main"),
    ("UCQ6LlsI7Bbj2yhSqLMI1gGA", "랑", "main"),
    ("UC5qsIJIixQI5k2FfkW1j1NQ", "리제", "replay"),
    ("UCUj4JItmvebxPBfmGcJHsNQ", "유니", "replay"),
    ("UCOAD3RLV7uC3uc39ok7NLyg", "타비", "replay"),
    ("UCmmzr9DL0_t5ui1TAZjv-nA", "나나", "replay"),
    ("UCfoPMrULJvdKN8GlBZJwqHg", "시부키", "replay"),
    ("UCmw0eKk5uOv029SScRRRfqw", "린", "replay"),
    ("UCnnR7k28ItzN1GAYx2rQ1rw", "강지", "replay"),
    ("UCW3wobzj-JJE_TNs7ysJPiQ", "마시로", "replay"),
    ("UCVZcw2SMyL6h5CfKSCs42_A", "리코", "replay"),
    ("UCsfl49B6oPk_l2sQ29NTCrg", "메리", "replay"),
    ("UCJz5aRHEMTL10zLfMj5hVmg", "후야", "replay"),
    ("UCLqOqHMtSF4qV30nm2fQdYw", "히요리", "replay"),
    ("UCVtHg1HdM0QWInWH5QxUL3A", "토아", "replay"),
    ("UCc1rcuA00rW1S-SMOWgjl8Q", "랑", "replay"),
]

# (channel_id, default member or "", label) — all checked on the live channel page
# 곡 하나만 잘라 올리는 채널은 네 번째 값에 "songs"를 붙인다 (제목에 'cover' 같은 말이 없어도 곡으로 담는다)
FAN_CHANNELS = [
    ("UCOFsXQb2-VOxdLseDjf2ByQ", "강지", "sinroni", "songs"),      # 강지 노래 클립
    ("UCXN7c84ft1lgsO1-PS93yYQ", "리코", "이베리코의 일대기"),      # 리코 클립
    ("UC3ZQgHXwvfU0Aab7Sz8jqig", "리코", "리코의 노래방 아카이브"),  # 리코 라이브 커버
    ("UCm4aofdqHmbuqAjaTuyE-Ow", "", "어오세 저장소"),              # 3기 라이브 완곡
    ("UCOxPAySO8QqHUQlpiMBIvLg", "", "히나&린 노래 아카이브"),       # 히나·린
    ("UCGOO_i-GZBGw0zcwocXJYMw", "리제", "리제 노래 아카이브"),      # 리제
    ("UCoAZ0yRPISZT3jTuLJD2l9g", "시부키", "시부키얏호우"),          # 시부키
    ("UCKHyVDFH8gxvwem91bdahaw", "마시로", "시로 노래저장소"),       # 마시로
    ("UC9TXPz9A--ZmDIajoZ8B86A", "메리", "메리메릿치"),             # 메리
    ("UCJy0HyRg47N3glFYmI47hrg", "메리", "메리마루"),               # 메리
    ("UCzJXIUpHY5Pb2klkZ-okpLA", "메리", "토키노 메리 팬계정"),       # 메리
    ("UCorgDgaYZ0ABl-25bmlKbqA", "히요리", "히요리노래모음"),        # 히요리
    ("UC5AWm5mgrnL6NghNzceEEtA", "나나", "너 나나한테 사로잡힌거야"),  # 나나
    ("UCJ7BhFpj0kY6LgtoY5aciRw", "", "멋쉬멋쉬룸"),                 # 나나 중심
    ("UCqzw5-WH7iLU0-svf5-gyhw", "", "레낭의 클립"),               # 여러 멤버 커버
    ("UC5XHLIjgzAi4YrIQ2qfWCOQ", "", "노래올리는파스텔"),            # 여러 멤버 커버
    ("UCFPUDOa4VjGr0vc8yL7fElg", "", "버츄얼 음악상자"),              # 버튜버 노래
    ("UCa3ZJe1WGlUcjROMB8K6ArQ", "", "서트 클립"),                 # 커버·듀엣 편집
    ("UCnVjXVIc8VtK0CfjC4zscRw", "", "핑크빛 피엔나"),              # 커버 클립
]

MAIN_PAGES = 46     # up to ~2,300 videos per main channel (강지 본채널은 2,186개라 옛 커버까지 담으려면 필요)
REPLAY_PAGES = 22   # up to ~1100 videos per replay channel
FAN_PAGES = 12      # up to ~600 videos per fan channel

units = {"used": 0}


def log(*a):
    print(*a, flush=True)


def api(endpoint, params, cost=1):
    if not KEY:
        sys.exit("YOUTUBE_API_KEY is not set")
    if units["used"] + cost > MAX_UNITS:
        return None
    q = dict(params)
    q["key"] = KEY
    url = API + endpoint + "?" + urllib.parse.urlencode(q, doseq=True)
    digest = hashlib.sha1(url.replace(KEY, "x").encode()).hexdigest()
    path = os.path.join(CACHE, digest + ".json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    for attempt in range(4):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                body = json.load(r)
            units["used"] += cost
            os.makedirs(CACHE, exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(body, f)
            return body
        except urllib.error.HTTPError as e:
            text = e.read().decode("utf-8", "replace")
            if e.code in (403, 404) and "commentsDisabled" in text:
                return {"items": [], "disabled": True}
            if e.code == 429 or e.code >= 500:
                time.sleep(1.5 * (attempt + 1))
                continue
            log("  ! HTTP", e.code, endpoint, text[:160])
            return {"items": [], "error": e.code}
        except Exception as e:
            time.sleep(1.5 * (attempt + 1))
            log("  ! retry", endpoint, repr(e)[:120])
    return {"items": [], "error": "gave up"}


def paged(endpoint, params, max_pages):
    out, token = [], None
    for _ in range(max_pages):
        p = dict(params)
        if token:
            p["pageToken"] = token
        body = api(endpoint, p)
        if not body:
            break
        out.extend(body.get("items", []))
        token = body.get("nextPageToken")
        if not token:
            break
    return out


def chunks(seq, n):
    for i in range(0, len(seq), n):
        yield seq[i:i + n]


def iso_duration(text):
    m = re.match(r"^P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$", text or "")
    if not m:
        return 0
    d, h, mi, s = (int(x) if x else 0 for x in m.groups())
    return ((d * 24 + h) * 60 + mi) * 60 + s


def hhmmss(sec):
    sec = int(sec)
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


# ---------------- collect ----------------

def collect():
    vpath = os.path.join(CACHE, "videos.json")
    if os.path.exists(vpath):
        with open(vpath, encoding="utf-8") as f:
            log("collect: using cached .cache/videos.json")
            return json.load(f)

    targets = [(c[0], c[1], c[2], MAIN_PAGES if c[2] == "main" else REPLAY_PAGES) for c in CHANNELS]
    targets += [(c[0], c[1], "fan", FAN_PAGES) for c in FAN_CHANNELS]
    labels = {c[0]: c[2] for c in FAN_CHANNELS}
    song_only = {c[0] for c in FAN_CHANNELS if len(c) > 3 and c[3] == "songs"}

    log("== channels ==")
    ch_meta = {}
    for batch in chunks([t[0] for t in targets], 50):
        body = api("channels", {"part": "snippet,contentDetails", "id": ",".join(batch)})
        for it in (body or {}).get("items", []):
            ch_meta[it["id"]] = {
                "title": it["snippet"]["title"],
                "uploads": it["contentDetails"]["relatedPlaylists"].get("uploads"),
            }
    log(f"  resolved {len(ch_meta)}/{len(targets)} channels")

    videos = {}
    order = []
    for cid, member, source, pages in targets:
        meta = ch_meta.get(cid)
        if not meta or not meta["uploads"]:
            log(f"  ! no uploads playlist: {member}/{source} {cid}")
            continue
        items = paged("playlistItems", {"part": "snippet,contentDetails", "playlistId": meta["uploads"], "maxResults": 50}, pages)
        vids = []
        for it in items:
            vid = (it.get("contentDetails") or {}).get("videoId") or (it.get("snippet") or {}).get("resourceId", {}).get("videoId")
            if vid:
                vids.append((vid, it.get("snippet") or {}))
        log(f"  {member or '-':4s}/{source:6s} {len(vids):4d} videos  [{meta['title'][:34]}]")
        for vid, sn in vids:
            if vid not in videos:
                order.append(vid)
            videos[vid] = {
                "title": sn.get("title", ""),
                "desc": sn.get("description", ""),
                "publishedAt": sn.get("publishedAt", ""),
                "member": member,
                "source": source,
                "channel": labels.get(cid) or meta["title"],
                "duration": 0,
                "songOnly": cid in song_only or bool((videos.get(vid) or {}).get("songOnly")),
            }
    log(f"  unique videos: {len(videos)} units={units['used']}")

    log("== durations ==")
    for batch in chunks(list(videos.keys()), 50):
        body = api("videos", {"part": "contentDetails,snippet", "id": ",".join(batch), "maxResults": 50})
        for it in (body or {}).get("items", []):
            v = videos.get(it["id"])
            if not v:
                continue
            v["duration"] = iso_duration((it.get("contentDetails") or {}).get("duration"))
            sn = it.get("snippet") or {}
            v["title"] = sn.get("title") or v["title"]
            if sn.get("publishedAt"):
                v["publishedAt"] = sn["publishedAt"]
            if len(sn.get("description", "")) > len(v["desc"]):
                v["desc"] = sn["description"]
    log(f"  done units={units['used']}")

    os.makedirs(CACHE, exist_ok=True)
    with open(vpath, "w", encoding="utf-8") as f:
        json.dump({"order": order, "videos": videos}, f, ensure_ascii=False)
    return {"order": order, "videos": videos}


# ---------------- text helpers ----------------

TS_RE = re.compile(
    r"^[\s\-–—•*·○●◆◇■□▶▷►→>)\]\[\(]*"
    r"((?:\d{1,2}:)?\d{1,2}:\d{2})"
    r"[\s\]\)】]*[-–—:.)\]|]*\s*(.*)$"
)

JUNK_VIDEO = ["핫클립", "클립 모음", "[클립]", "하이라이트", "티저", "teaser", "예고", "트레일러",
              "trailer", "비하인드", "메이킹", "making", "리액션", "축하", "생일 축하", "컴백",
              "굿즈", "goods", "공지", "모집", "데뷔 모음", "mv 반응", "숏", "#shorts"]

NOISE = ["오프닝", "opening", "인사", "하이루", "시작합니다", "대기", "저챗", "잡담", "티키타카",
         "방종", "마무리", "엔딩", "클로징", "closing", "휴식", "화장실", "식사", "밥먹", "간식",
         "광고", "공지", "투표", "랭크", "게임", "마인크래프트", "리그오브레전드", "발로란트",
         "배그", "배틀그라운드", "테라리아", "스팀", "시청자", "채팅", "구독", "좋아요", "알림",
         "멤버십", "후원", "슈퍼챗", "도네", "브금", "bgm", "로딩", "리액션", "감상", "하이라이트",
         "미리보기", "예고", "티저", "트레일러", "메이킹", "비하인드", "근황", "잡소리", "토크",
         "수다", "질문", "이벤트", "추첨", "경품", "굿즈", "케이크", "디스코드", "인스타", "유튜브",
         "치지직", "오늘의", "출석", "일정", "스케줄", "정산", "숙제", "공부", "운동", "산책",
         "요리", "먹방", "쿡방", "발성", "just chatting", "로딩", "loading", "명조 스토리", "썸네일", "thumbnail", "목풀", "목 풀", "웜업", "warm up", "기상", "인트로",
         "엔딩크레딧", "크레딧", "멘트", "마무리 인사", "자리비움", "쉬는시간", "노래방 기계",
         "입장", "디코", "전말", "사건", "방송 시작", "방송 끝", "방송을 시작", "방송 마무리",
         "오픈", "1부", "2부", "3부", "4부", "휴방", "같이보기", "선곡", "신청곡 안내",
         "마이크", "세팅", "음질", "카메라", "설명회", "모집", "데뷔", "티저", "하이라이트",
         "타임라인", "챕터", "chapter", "다시보기 구간", "본편", "풀영상"]

COVER_MARK = ["cover", "커버", "カバー", "歌ってみた", "불러보았다", "불러봄", "불러봤",
              "불렀습니다", "불러봤습니다", "불러 봤", "노래방", "가라오케", "カラオケ", "karaoke",
              "메들리", "メドレー", "medley", "듀엣", "duet", "노래 모음", "노래모음", "정식음원",
              "풀버전", "노래 커버", "커버곡", "노래해봄", "노래 불러"]
ORIG_MARK = ["original", "오리지널", "オリジナル", "official mv", "official m/v", "m/v", "mv",
             "디지털 싱글", "digital single", "오리지널곡"]
STREAM_MARK = ["노래방", "가라오케", "カラオケ", "歌枠", "歌配信", "노래 모음", "노래모음", "셋리스트",
               "setlist", "노래뱅", "노래방송", "노래 방송", "karaoke"]
# '노래방'이라는 말 없이 '노래부르기'처럼만 적힌 다시보기까지 노래 방송으로 본다
SING_MARK = STREAM_MARK + ["노래부르", "노래 부르", "노래불러", "노래 불러", "부르기", "가창",
                          "노래함", "노래 함", "singing"]
SING_BLOCK = ["노래 추천", "노래 듣", "노래 연습", "발성", "노래방 기계", "노래 이야기",
              "노래 얘기", "노래 소개", "노래 취향", "신청곡 안내", "같이 보", "리액션"]

# 팬 채널: 노래·커버 성격만 골라 담는다 ('클립'·'라이브'만으로는 잡담 클립까지 걸려서 안 씀)
FAN_SONG_MARK = ["cover", "커버", "カバー", "歌ってみた", "노래", "song", "불렀", "불러", "부른",
                 "축가", "듀엣", "duet", "노래방", "가라오케", "karaoke", "메들리", "メドレー",
                 "원곡", "live cover", "라이브 커버", "라이브cover", "livecover"]
# 팬 채널이라도 곡 영상이 아닌 것
FAN_SONG_BLOCK = ["순위", "랭킹", "ranking", "top 1", "top10", "top 10", "집계", "리액션", "반응",
                  "노래 추천", "추천", "모음zip", "노래 모음", "플레이리스트", "playlist"]

# 약한 표지("노래" 한 단어, 12분 이하)를 커버로 볼 때 걸러야 하는 제목
WEAK_COVER_BLOCK = ["노래 추천", "추천", "연습", "노래방 기계", "노래 듣", "같이 보", "리액션",
                    "선곡", "플레이리스트", "playlist", "노래 소개", "노래 이야기", "노래 얘기",
                    "노래 취향", "신청곡", "노래 찾", "노래 알려", "노래 틀", "노래 제목", "노래방 오픈",
                    "노래 연습", "목풀", "발성", "웜업"]

# 팬 채널 곡명이 이 말만 남으면 버린다
GENERIC_TITLE = ["노래모음", "노래 모음", "playlist", "플레이리스트", "노래", "clip", "클립", "커버", "cover", "라이브"]

BRAND = ["스텔라이브", "stellive", "ステライブ", "stella mode:on", "stella mode", "stellive"]

MEMBER_ALIASES = [
    ("강지", ["강지", "kangji", "kang ji", "kang-ji"]),
    ("리제", ["리제", "lize", "rize", "akane lize", "아카네"]),
    ("유니", ["유니", "yuni", "ayatsuno yuni", "아야츠노"]),
    ("히나", ["히나", "hina", "shirayuki hina", "시라유키"]),
    ("린", ["린", "rin", "aokumo rin"]),
    ("타비", ["타비", "tabi", "arahashi tabi", "arahashi", "아라하시"]),
    ("시부키", ["시부키", "shibuki", "tenko shibuki", "텐코"]),
    ("리코", ["리코", "riko", "yuzuha riko", "yuzuha", "유즈하"]),
    ("나나", ["나나", "nana", "hanako nana", "하나코나나", "하나코 나나", "하나코"]),
    ("메리", ["메리", "mary", "tokino mary", "토키노"]),
    ("마시로", ["마시로", "mashiro", "neneko mashiro", "네네코"]),
    ("후야", ["후야", "huya", "sakihane huya", "사키하네"]),
    ("히요리", ["히요리", "hiyori", "hanayo hiyori", "하나요"]),
    ("토아", ["토아", "toa", "shizuki toa", "시즈키"]),
    ("랑", ["랑", "rang", "kogane rang", "코가네"]),
]


# 이름 일부가 다른 단어와 겹칠 때 (유니버스, 유니콘 …)
NAME_BLOCK = {
    "유니": "(?!버스|콘|폼|코드|온|트)",
    "나나": "(?!무|스)",
    "메리": "(?!크리스마스)",
}


def norm(text):
    t = (text or "").lower()
    for b in BRAND:
        t = t.replace(b, " ")
    return re.sub(r"\s+", " ", t)


def has_any(text, words):
    low = (text or "").lower()
    return any(w.lower() in low for w in words)


def clean_text(s):
    s = re.sub(r"[\[\]【】(){}<>\"'“”‘’]", " ", s or "")
    s = re.sub(r"\s+", " ", s).strip(" -–—:·.,|/")
    return s


def is_noise(text):
    low = (text or "").strip()
    if low.startswith("~"):
        return True
    if re.search(r"[ㅋㅎㅠㅜ]{2,}|[!?]{2,}", low):
        return True
    return has_any(low, NOISE)


def clean_song_line(name):
    n = name or ""
    n = re.sub(r"^[~\-–—\s]+", "", n)
    n = re.sub(r"^\d{1,2}\s*[.)]\s*", "", n)
    n = re.sub(r"^\d{1,2}\s+(?=\S)", "", n) if re.match(r"^\d{1,2}\s+[A-Za-z가-힣]", n) else n
    n = re.sub(r"^\d{1,2}:\d{2}(?::\d{2})?\s*", "", n)
    n = re.sub(r"^[|｜\s]+", "", n)
    n = re.sub(r"[♬♪🎵🎶]+", "", n)
    n = re.sub(r"\s*[🐈🐾🐱]‍?[🐈🐾🐱]?\s*", " ", n)
    return re.sub(r"\s+", " ", n).strip(" -–—:·.,|/~")


def video_is_junk(title):
    return has_any(title, JUNK_VIDEO)


def members_in(title):
    """멤버 이름이 제목에 나온 순서대로. 짧은 이름은 글자 경계를 본다."""
    low = (title or "").lower()
    hits = []
    for canon, aliases in MEMBER_ALIASES:
        best = None
        for a in aliases:
            if a.isascii():
                m = re.search(r"(?<![a-z0-9])" + re.escape(a) + r"(?![a-z0-9])", low)
            elif len(a) >= 2:
                m = re.search(re.escape(a) + NAME_BLOCK.get(a, ""), low)
            else:
                m = re.search(r"(?<![가-힣])" + re.escape(a) + r"(?![가-힣])", low)
            if m and (best is None or m.start() < best):
                best = m.start()
        if best is not None:
            hits.append((best, canon))
    return [c for _, c in sorted(hits)]


def song_title_from_video(title):
    t = title or ""
    t = re.sub(r"^【[^】]*】\s*", "", t)
    t = re.sub(r"^(?:\[|【)?(?:MV|M/V|Official(?:\s*(?:MV|Video|Music Video))?|Lyrics?|Music Video|4K|풀버전|Full)(?:\]|】)?\s*", "", t, flags=re.I)
    t = re.sub(r"(?:\[|【)?(?:MV|M/V|Official\s*(?:MV|Video|Music Video)|4K|Full Ver\.?)(?:\]|】)?", "", t, flags=re.I)
    t = re.sub(r"\[\s*(?:original|오리지널|オリジナル)\s*\]", "", t, flags=re.I)
    t = re.sub(r"\b(?:cover|커버|カバー|歌ってみた|노래방|가라오케|カラオケ|karaoke)\b", "", t, flags=re.I)
    t = re.sub(r"(?:불렀습니다|불러봤습니다|불러봄|불러보았다|노래 커버|커버곡|노래해봄|풀버전|정식음원)", "", t)
    t = re.sub(r"[|｜]\s*(?:STELLIVE|스텔라이브).*$", "", t, flags=re.I)
    t = re.sub(r"\s+\[[^\]]*$", "", t)
    t = re.sub(r"\s*(?:노래를|노래도|곡을|노래)\s*[!?.]*\s*$", "", t)
    t = re.sub(r"\s+", " ", t).strip(" -–—:·.,|/+【】[]")
    t = strip_member_credit(t, loose=True) or t
    return t or clean_text(title)


def fan_song_title(title):
    """팬 채널 제목에서 멤버 이름과 'cover' 같은 꼬리표를 걷어낸 곡명."""
    t = (title or "").strip()
    t = re.sub(r"^\[?\s*\d{4}[-.\s]\d{1,2}[-.\s]\d{1,2}\s*\]?\s*", "", t)

    # "[시라유키 히나] 心做し Live Cover", "하나코나나 - LOSER" 처럼 앞에 멤버가 붙은 경우
    m = re.match(r"^[\[\(【]\s*([^\]\)】]{2,30})\s*[\]\)】]\s*", t)
    if m and members_in(m.group(1)):
        t = t[m.end():]
    m = re.match(r"^((?:[가-힣]{2,6}\s?){1,2})\s*[-–—:·,]\s*", t)
    if m and members_in(m.group(1)):
        t = t[m.end():]

    bars = [p for p in re.split(r"\s*\|\s*", t) if p.strip()]
    if len(bars) > 1:
        keepb = [p for p in bars if not members_in(p)]
        if keepb and len(keepb) < len(bars):
            t = " ".join(keepb)

    dash = [p for p in re.split(r"\s+[-–—]\s+", t) if p.strip()]
    if len(dash) > 1:
        keepd = [p for p in dash if not members_in(p)]
        if len(keepd) < len(dash):
            t = keepd[0] if keepd else dash[0]

    # "MILLENNIUM PARADE-U/하나코 나나 Live Cover" 처럼 곡/멤버로 쓰인 경우만
    seg = [p for p in re.split(r"\s*/\s*", t) if p.strip()]
    if len(seg) > 1 and members_in(seg[-1]):
        t = "/".join(seg[:-1])

    # 맨 앞에 붙은 멤버 이름("하나코나나 요네즈 켄시 loser")
    for _, aliases in MEMBER_ALIASES:
        for a in sorted(aliases, key=len, reverse=True):
            mm = re.match(r"^\s*" + re.escape(a) + r"\s*[-–—:·,)\]】]?\s*", t, flags=re.I)
            if mm and mm.end() > 0:
                t = t[mm.end():]
                break

    t = re.sub(r"\[(?:가사|해석|가사/해석|클립|full|풀버전|4k|1080p|60fps)[^\]]*\]", " ", t, flags=re.I)
    t = re.sub(r"\((?:가사|해석|가사/해석|자막|번역|자막,번역|자막|번역|\d{1,2})\)", " ", t)
    t = re.sub(r"(?:live\s*)?(?:cover|커버|カバー|歌ってみた)\s*\.?", " ", t, flags=re.I)
    t = re.sub(r"\b(?:clip|클립|라이브|live|축가|듀엣|duet|노래방|가라오케|karaoke|full ver\.?|풀버전|원곡|노래)\b", " ", t, flags=re.I)
    t = re.sub(r"[【】\[\]]", " ", t)
    t = re.sub(r"\s*/?\s*\d{4}[\s.-]\d{1,2}[\s.-]\d{1,2}\s*$", " ", t)
    t = re.sub(r"^\d{4,8}[.\s]?\d{0,2}[.\s]?\d{0,2}\s*", " ", t)
    t = re.sub(r"[♬♪🎵🎶]", " ", t)
    t = re.sub(r"\s+", " ", t).strip(" -–—:·.,|/+「」")
    return t or song_title_from_video(title)


def parse_timestamps(description, duration_sec, video_title=""):
    out = []
    vt = norm(video_title)
    if not description:
        return out
    for raw in description.splitlines():
        line = raw.strip()
        if not line or len(line) > 200:
            continue
        m = TS_RE.match(line)
        if not m:
            continue
        stamp, rest = m.group(1), m.group(2)
        parts = [int(p) for p in stamp.split(":")]
        h, mi, s = (parts[0], parts[1], parts[2]) if len(parts) == 3 else (0, parts[0], parts[1])
        if mi > 59 or s > 59:
            continue
        sec = h * 3600 + mi * 60 + s
        if duration_sec and sec >= duration_sec:
            continue
        name = clean_song_line(clean_text(rest))
        name = re.sub(r"^(?:start|begin|시작|曲|곡명)\s*[:：]?\s*", "", name, flags=re.I)
        if not name or len(name) < 2 or len(name) > 70:
            continue
        if re.fullmatch(r"[\d\s:.\-–—|]+", name) or is_noise(name):
            continue
        if vt and len(norm(name)) >= 2 and norm(name) in vt:
            continue
        out.append((sec, name))
    return out


def looks_like_song_line(name):
    """노래방 채팅/설명란 목록은 보통 '가수 - 곡' 이거나 짧은 곡명이다."""
    if not name:
        return False
    if is_noise(name):
        return False
    if re.search(r"\s[-–—]\s", name):
        return True
    if re.match(r"^[\w\s]{2,30}\s*/\s*", name):
        return True
    if re.search(r"(게임|시작|종료|타임라인|챕터|하이라이트|리액션|감상|토크|수다|공지|이벤트)", name):
        return False
    return len(name) <= 26


def classify_main(title, duration_sec):
    n = norm(title)
    if video_is_junk(title):
        return None
    # 해시태그를 잔뜩 단 숏폼·홍보 영상은 곡 목록에서 뺌
    if (title or "").count("#") >= 2:
        return None
    if has_any(n, ORIG_MARK) and not has_any(n, ["cover", "커버", "カバー", "歌ってみた", "カラオケ", "노래방"]):
        if duration_sec and duration_sec > 20 * 60:
            return None
        if duration_sec and duration_sec < 60:
            return None
        return "original"
    if has_any(n, COVER_MARK):
        if duration_sec and duration_sec > 25 * 60:
            return None
        if duration_sec and duration_sec < 40:
            return None
        return "cover"
    # '강지 - 눈꽃', '그리운 날, 그리운 널 - 강지'처럼 곡 제목에 멤버 이름만 붙은 곡
    # ('cover'·'노래' 같은 말이 없어도 곡 영상이다. 말줄임·물음표가 붙은 잡담 클립은 뺀다)
    if duration_sec and 60 <= duration_sec <= 12 * 60 and members_in(title) \
            and strip_member_credit(title) != title.strip():
        if not has_any(n, NOISE) and not has_any(n, WEAK_COVER_BLOCK) \
                and not re.search(r"\?|\.\.\.|…", title):
            return "cover"
    # '노래' 한 단어만 있는 짧은 영상도 커버로 (잡담·게임 클립은 제외)
    if has_any(n, ["노래", "song", "불렀", "부른", "라이브", "live", "축가", "듀엣", "duet", "클립", "clip"]):
        if has_any(n, WEAK_COVER_BLOCK) or has_any(n, NOISE):
            return None
        if re.search(r"\?|\.\.\.|…", title):
            return None
        # 곡명 구조('가수 - 곡')나 커버·노래방 표지가 있을 때만 곡으로 본다
        if not (has_any(n, ["cover", "커버", "カバー", "歌ってみた", "노래방", "가라오케", "カラオケ", "karaoke"])
                or re.search(r"\s[-–—]\s|\s[|｜]\s", title)):
            return None
        if duration_sec and 45 <= duration_sec <= 12 * 60:
            return "cover"
    return None


def stream_song_video(title):
    """True when a long video is a singing stream worth parsing for timestamps."""
    if video_is_junk(title):
        return False
    n = norm(title)
    if not has_any(n, SING_MARK):
        return False
    if has_any(n, SING_BLOCK):
        return False
    return True


# 방송 챕터 목록에 자주 나오는 말 (곡 목록과 구분할 때만 쓴다)
CHAPTER_WORD = ["시작", "등장", "플레이", "맞추기", "랭크", "인터뷰", "결과", "마이크", "방종",
                "잡담", "휴식", "이동", "대기", "준비", "오픈", "엔딩", "인트로", "타임라인", "챕터"]


def desc_song_list(title, desc, dur):
    """설명란 타임스탬프가 곡 목록인지 판단해서 [(초, 곡명)] 을 돌려준다."""
    if dur < 300 or not desc or video_is_junk(title):
        return []
    stamps = parse_timestamps(desc, dur, title)
    if len(stamps) < 4:
        return []
    ratio = sum(1 for _, n in stamps if looks_like_song_line(n)) / len(stamps)
    if ratio < 0.6:
        return []
    if not stream_song_video(title):
        # 제목에 노래 표지가 없을 때: 게임·잡담 방송의 챕터 목록과 구분한다
        if has_any(title, NOISE):
            return []
        if re.search(r"타임라인|timeline|챕터|chapter", desc, re.I):
            return []
        if len(stamps) < 20:
            return []
        lengths = sorted(len(n) for _, n in stamps)
        if lengths[len(lengths) // 2] > 16:
            return []
        if sum(1 for _, n in stamps if has_any(n, CHAPTER_WORD)) > len(stamps) * 0.3:
            return []
    return stamps


def fan_song_video(title):
    if video_is_junk(title):
        return False
    n = norm(title)
    if has_any(n, FAN_SONG_BLOCK):
        return False
    return has_any(n, FAN_SONG_MARK)


def song_clip_video(title, duration_sec, found):
    """곡 하나만 잘라 올리는 채널용: 제목에 멤버가 있고 길이가 곡 길이면 곡으로 본다."""
    if not found or video_is_junk(title):
        return False
    if has_any(title, FAN_SONG_BLOCK):
        return False
    if duration_sec and not (30 <= duration_sec <= 12 * 60):
        return False
    return True


def strip_member_credit(title, loose=False):
    """'강지 - 눈꽃', '그리운 날 - 강지'처럼 끝이나 앞에 붙은 멤버 이름을 걷어낸다.

    loose=True 면 구분자 없이 띄어쓰기만 된 끝부분('... cover 강지')까지 걷어낸다.
    """
    t = (title or "").strip()
    for _, aliases in MEMBER_ALIASES:
        for a in sorted(aliases, key=len, reverse=True):
            pat = re.escape(a)
            t = re.sub(r"^\s*" + pat + r"\s*[-–—:|]\s*", "", t, flags=re.I)
            t = re.sub(r"\s*[-–—:|]\s*" + pat + r"\s*$", "", t, flags=re.I)
            if loose:
                t = re.sub(r"\s+" + pat + r"\s*$", "", t, flags=re.I)
    return t.strip()


def song_stream_hint(title, desc, dur):
    """다시보기에서 댓글 타임스탬프를 뒤질 만한 영상인지. 노래 키워드가 없으면 댓글은 보지 않는다."""
    return dur >= 300 and stream_song_video(title)


# ---------------- build ----------------

def interleave_by_member(ids, videos):
    """댓글 예산이 멤버 한 명에 몰리지 않게, 멤버별로 옛 영상부터 돌아가며 준다."""
    groups = {}
    for vid in ids:
        groups.setdefault(videos[vid]["member"] or "?", []).append(vid)
    for g in groups.values():
        g.sort(key=lambda x: videos[x]["publishedAt"] or "")
    out = []
    order = sorted(groups)
    i = 0
    while True:
        added = False
        for m in order:
            g = groups[m]
            if i < len(g):
                out.append(g[i])
                added = True
        if not added:
            break
        i += 1
    return out


def build(store):
    videos = store["videos"]
    order = store["order"]
    songs = []
    comment_targets = []

    for vid in order:
        v = videos[vid]
        dur, title, source = v["duration"], v["title"], v["source"]
        thumb = f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg"
        found = members_in(title)
        member = v["member"] or (found[0] if found else "")
        if source == "fan":
            if found:
                # 채널 기본 멤버와 제목 속 멤버가 다르면 제목을 따른다 (여러 멤버 곡을 모으는 채널)
                member = v["member"] if v["member"] in found else found[0]
            elif not member:
                continue
        elif member == "공식" and found:
            # 공식 채널 곡은 제목에 이름이 있으면 그 멤버 곡으로 보여 준다
            member = found[0]
        if source == "fan":
            members = list(dict.fromkeys(found + ([member] if member else [])))
        else:
            members = [member] if member else []
        base = {
            "member": member,
            "members": members,
            "videoId": vid,
            "videoTitle": title,
            "publishedAt": v["publishedAt"],
            "thumbnail": thumb,
            "source": source,
            "channel": v["channel"],
        }

        stamps = desc_song_list(title, v["desc"], dur)
        if stamps:
            for sec, name in stamps:
                songs.append({**base, "id": f"{vid}_{sec}", "title": name, "type": "live_timestamp",
                              "startSec": sec, "timeLabel": hhmmss(sec)})
            continue

        if source == "fan":
            keep = song_clip_video(title, dur, found) if v.get("songOnly") else fan_song_video(title)
            if keep and (not dur or 30 <= dur <= 15 * 60):
                ftitle = fan_song_title(title)
                if ftitle and len(ftitle) >= 3 and not has_any(ftitle.strip(), GENERIC_TITLE):
                    songs.append({**base, "id": f"{vid}_0", "title": ftitle, "type": "live_clip",
                                  "startSec": 0, "timeLabel": ""})
            continue

        if source == "main":
            typ = classify_main(title, dur)
            if typ:
                # 듀엣·합창은 제목에 나온 멤버 모두로 검색되게
                duet = list(dict.fromkeys(found + ([member] if member else [])))
                songs.append({**base, "members": duet, "id": f"{vid}_0",
                              "title": song_title_from_video(title), "type": typ,
                              "startSec": 0, "timeLabel": ""})
            continue

        # replay: 설명란에 곡 목록이 없으면 댓글 타임스탬프를 본다
        if song_stream_hint(title, v["desc"], dur):
            comment_targets.append(vid)

    # comments: replay singing streams whose description had no usable chapter list
    comment_targets = interleave_by_member(comment_targets, videos)
    cpath = os.path.join(CACHE, "comments.json")
    cdata = {}
    if os.path.exists(cpath):
        with open(cpath, encoding="utf-8") as f:
            cdata = json.load(f)
    calls = 0
    for vid in comment_targets:
        if vid in cdata:
            got = cdata[vid]
        else:
            if calls >= COMMENT_BUDGET or units["used"] >= MAX_UNITS:
                continue
            body = api("commentThreads", {"part": "snippet", "videoId": vid, "maxResults": 100,
                                          "order": "relevance", "textFormat": "plainText"})
            calls += 1
            raw = []
            for c in (body or {}).get("items", []):
                raw.append((((c.get("snippet") or {}).get("topLevelComment") or {}).get("snippet") or {}).get("textOriginal", ""))
            if not any(parse_timestamps(t, videos[vid]["duration"], videos[vid]["title"]) for t in raw) and not (body or {}).get("disabled"):
                body2 = api("commentThreads", {"part": "snippet", "videoId": vid, "maxResults": 100,
                                               "order": "time", "textFormat": "plainText"})
                calls += 1
                for c in (body2 or {}).get("items", []):
                    raw.append((((c.get("snippet") or {}).get("topLevelComment") or {}).get("snippet") or {}).get("textOriginal", ""))
            cdata[vid] = raw
        v = videos[vid]
        got = []
        for text in cdata[vid]:
            got.extend(parse_timestamps(text, v["duration"], v["title"]))
        got = [(sec, name) for sec, name in got if looks_like_song_line(name)]
        thumb = f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg"
        if len(got) >= 3:
            for sec, name in got:
                songs.append({
                    "id": f"{vid}_{sec}", "title": name, "member": v["member"], "members": [v["member"]],
                    "type": "live_timestamp", "videoId": vid, "videoTitle": v["title"], "startSec": sec,
                    "timeLabel": hhmmss(sec), "publishedAt": v["publishedAt"], "thumbnail": thumb,
                    "source": v["source"], "channel": v["channel"],
                })
    if calls:
        os.makedirs(CACHE, exist_ok=True)
        with open(cpath, "w", encoding="utf-8") as f:
            json.dump(cdata, f, ensure_ascii=False)

    seen, out = set(), []
    for s in songs:
        key = (s["videoId"], s["startSec"])
        nkey = (s["videoId"], re.sub(r"\s+", "", s["title"]).lower())
        if key in seen or nkey in seen:
            continue
        seen.add(key)
        seen.add(nkey)
        out.append(s)
    out.sort(key=lambda s: (s["publishedAt"] or ""), reverse=True)

    stats, members, sources = {}, {}, {}
    for s in out:
        stats[s["type"]] = stats.get(s["type"], 0) + 1
        members[s["member"]] = members.get(s["member"], 0) + 1
        sources[s["source"]] = sources.get(s["source"], 0) + 1

    os.makedirs(DATA, exist_ok=True)
    payload = {
        "generatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "total": len(out),
        "stats": stats,
        "members": members,
        "sources": sources,
        "songs": out,
    }
    with open(os.path.join(DATA, "songs.json"), "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
    log(f"wrote {len(out)} songs -> data/songs.json")
    log("types:", stats)
    log("members:", members)
    log("sources:", sources)
    log(f"api units used this run ~{units['used']} (comment calls {calls})")
    return payload


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "all"
    if mode in ("collect", "all"):
        store = collect()
    else:
        with open(os.path.join(CACHE, "videos.json"), encoding="utf-8") as f:
            store = json.load(f)
    if mode in ("build", "all"):
        build(store)


if __name__ == "__main__":
    main()
