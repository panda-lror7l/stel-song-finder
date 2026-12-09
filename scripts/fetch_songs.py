#!/usr/bin/env python3
"""Collect Stellive song data from YouTube and write data/songs.json.

Two stages, both cache-friendly:
  collect  -> .cache/videos.json   (channel + upload metadata, descriptions)
  build    -> data/songs.json      (classification + timestamp parsing)

Only channels/playlistItems/videos/commentThreads are used (no search.list),
so a full run costs well under the free 10,000 unit daily quota.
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

MAX_UNITS = int(os.environ.get("MAX_UNITS", "2600"))
COMMENT_BUDGET = int(os.environ.get("COMMENT_BUDGET", "400"))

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

MAIN_PAGES = 12     # up to ~600 videos per main channel
REPLAY_PAGES = 14   # up to ~700 videos per replay channel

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

    log("== channels ==")
    ch_meta = {}
    body = api("channels", {"part": "snippet,contentDetails", "id": ",".join(c[0] for c in CHANNELS)})
    for it in (body or {}).get("items", []):
        ch_meta[it["id"]] = {
            "title": it["snippet"]["title"],
            "uploads": it["contentDetails"]["relatedPlaylists"].get("uploads"),
        }
    log(f"  resolved {len(ch_meta)}/{len(CHANNELS)} channels")

    videos = {}
    order = []
    for cid, member, source in CHANNELS:
        meta = ch_meta.get(cid)
        if not meta or not meta["uploads"]:
            log(f"  ! no uploads playlist: {member}/{source} {cid}")
            continue
        pages = MAIN_PAGES if source == "main" else REPLAY_PAGES
        items = paged("playlistItems", {"part": "snippet,contentDetails", "playlistId": meta["uploads"], "maxResults": 50}, pages)
        vids = []
        for it in items:
            vid = (it.get("contentDetails") or {}).get("videoId") or (it.get("snippet") or {}).get("resourceId", {}).get("videoId")
            if vid:
                vids.append((vid, it.get("snippet") or {}))
        log(f"  {member:4s}/{source:6s} {len(vids):4d} videos  [{meta['title'][:34]}]")
        for vid, sn in vids:
            if vid not in videos:
                order.append(vid)
            videos[vid] = {
                "title": sn.get("title", ""),
                "desc": sn.get("description", ""),
                "publishedAt": sn.get("publishedAt", ""),
                "member": member,
                "source": source,
                "channel": meta["title"],
                "duration": 0,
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
         "마이크", "세팅", "음질", "카메라", "설명회", "모집", "데뷔", "티저", "하이라이트"]

COVER_MARK = ["cover", "커버", "カバー", "歌ってみた", "불러보았다", "불러봄", "불러봤", "노래방",
              "가라오케", "カラオケ", "karaoke", "메들리", "メドレー", "medley", "듀엣", "duet",
              "노래 모음", "노래모음", "정식음원", "풀버전"]
ORIG_MARK = ["original", "오리지널", "オリジナル", "official mv", "official m/v", "m/v", "mv",
             "디지털 싱글", "digital single", "오리지널곡"]
STREAM_MARK = ["노래방", "가라오케", "カラオケ", "歌枠", "歌配信", "노래 모음", "노래모음", "셋리스트",
               "setlist", "노래뱅", "노래방송", "노래 방송", "karaoke"]

BRAND = ["스텔라이브", "stellive", "ステライブ", "stella mode:on", "stella mode", "stellive"]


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
    n = re.sub(r"\s*[🐈🐾🐱]\u200d?[🐈🐾🐱]?\s*", " ", n)
    return re.sub(r"\s+", " ", n).strip(" -–—:·.,|/~")


def video_is_junk(title):
    return has_any(title, JUNK_VIDEO)


def song_title_from_video(title):
    t = title or ""
    t = re.sub(r"^【[^】]*】\s*", "", t)
    t = re.sub(r"^(?:\[|【)?(?:MV|M/V|Official(?:\s*(?:MV|Video|Music Video))?|Lyrics?|Music Video|4K|풀버전|Full)(?:\]|】)?\s*", "", t, flags=re.I)
    t = re.sub(r"(?:\[|【)?(?:MV|M/V|Official\s*(?:MV|Video|Music Video)|4K|Full Ver\.?)(?:\]|】)?", "", t, flags=re.I)
    t = re.sub(r"\b(?:cover|커버|カバー|歌ってみた|노래방|가라오케|カラオケ|karaoke)\b", "", t, flags=re.I)
    t = re.sub(r"[|｜]\s*(?:STELLIVE|스텔라이브).*$", "", t, flags=re.I)
    t = re.sub(r"\s+\[[^\]]*$", "", t)
    t = re.sub(r"\s+", " ", t).strip(" -–—:·.,|/+【】[]")
    return t or clean_text(title)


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
    """Karaoke chat lists usually read 'artist - song' or a short song title."""
    low = name.lower()
    if re.search(r"\s[-–—]\s", name):
        return True
    if re.match(r"^[\w\s]{2,30}\s*/\s*", name):
        return True
    return len(name) <= 26


def classify_main(title, duration_sec):
    n = norm(title)
    if video_is_junk(title):
        return None
    if has_any(n, ORIG_MARK) and not has_any(n, ["cover", "커버", "カバー", "歌ってみた", "カラオケ", "노래방"]):
        if duration_sec and duration_sec > 20 * 60:
            return None
        return "original"
    if has_any(n, COVER_MARK):
        if duration_sec and duration_sec > 25 * 60:
            return None
        return "cover"
    return None


def stream_song_video(title):
    """True when a long video is a singing stream worth parsing for timestamps."""
    if video_is_junk(title):
        return False
    n = norm(title)
    if not has_any(n, STREAM_MARK):
        return False
    if has_any(n, ["노래방 기계", "노래 연습", "발성"]):
        return False
    return True


# ---------------- build ----------------

def load_comments(vid):
    return None


def build(store):
    videos = store["videos"]
    order = store["order"]
    songs = []
    comment_targets = []

    for vid in order:
        v = videos[vid]
        dur, title, source = v["duration"], v["title"], v["source"]
        thumb = f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg"
        base = {
            "member": v["member"],
            "videoId": vid,
            "videoTitle": title,
            "publishedAt": v["publishedAt"],
            "thumbnail": thumb,
            "source": source,
        }

        if stream_song_video(title) and dur >= 300:
            stamps = parse_timestamps(v["desc"], dur, title)
            if len(stamps) >= 4 and sum(1 for _, n in stamps if looks_like_song_line(n)) >= len(stamps) * 0.6:
                for sec, name in stamps:
                    songs.append({**base, "id": f"{vid}_{sec}", "title": name, "type": "live_timestamp",
                                  "startSec": sec, "timeLabel": hhmmss(sec)})
                continue
            if source == "replay":
                comment_targets.append(vid)
            continue

        if source == "main":
            typ = classify_main(title, dur)
            if typ:
                songs.append({**base, "id": f"{vid}_0", "title": song_title_from_video(title), "type": typ,
                              "startSec": 0, "timeLabel": ""})

    # comments: replay singing streams whose description had no usable chapter list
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
        thumb = f"https://i.ytimg.com/vi/{vid}/mqdefault.jpg"
        if len(got) >= 3:
            for sec, name in got:
                songs.append({
                    "id": f"{vid}_{sec}", "title": name, "member": v["member"], "type": "live_timestamp",
                    "videoId": vid, "videoTitle": v["title"], "startSec": sec, "timeLabel": hhmmss(sec),
                    "publishedAt": v["publishedAt"], "thumbnail": thumb, "source": v["source"],
                })
        else:
            songs.append({
                "id": f"{vid}_0", "title": song_title_from_video(v["title"]), "member": v["member"],
                "type": "live_clip", "videoId": vid, "videoTitle": v["title"], "startSec": 0,
                "timeLabel": "", "publishedAt": v["publishedAt"], "thumbnail": thumb, "source": v["source"],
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

    stats, members = {}, {}
    for s in out:
        stats[s["type"]] = stats.get(s["type"], 0) + 1
        members[s["member"]] = members.get(s["member"], 0) + 1

    os.makedirs(DATA, exist_ok=True)
    payload = {
        "generatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "total": len(out),
        "stats": stats,
        "songs": out,
    }
    with open(os.path.join(DATA, "songs.json"), "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
    log(f"wrote {len(out)} songs -> data/songs.json")
    log("types:", stats)
    log("members:", members)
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
