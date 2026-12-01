"""클로저스 새 공지 -> 카카오톡 알림 (봇 부계정이 본계정 친구에게 전송).

사용:
  python notice.py                 # 새 글 확인 후 알림 (GitHub Actions가 실행)
  python notice.py --auth CODE     # 최초 1회: 인가 코드로 refresh token 발급
환경변수: KAKAO_REST_KEY, KAKAO_CLIENT_SECRET, KAKAO_REFRESH_TOKEN(부계정), KAKAO_FRIEND_UUID(본계정)
"""
import hashlib, json, os, re, sys, urllib.parse, urllib.request
from pathlib import Path

NEWS_URL = "https://www.naddic.co.kr/ko/game/cls/news"
BASE = "https://www.naddic.co.kr"
CATEGORIES = {"공지사항", "점검", "업데이트", "GM노트"}  # 이벤트, 상품도 원하면 추가
REDIRECT_URI = "https://localhost"
STATE = Path(__file__).with_name("state.json")
OLD_STATE = Path(__file__).with_name("last_seen.txt")

ITEM_RE = re.compile(
    r'<a class="tag-[^"]*" href="([^"]*contentNo=(\d+))">\[([^\]]+)\]</a>\s*'
    r'<a class="tit[^"]*" href="[^"]*">([^<]+)</a>'
)


def http(url, data=None, headers=None):
    body = urllib.parse.urlencode(data).encode() if data else None
    req = urllib.request.Request(url, body, {"User-Agent": "Mozilla/5.0", **(headers or {})})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read().decode()


def parse(html):
    """[(contentNo, 카테고리, 제목, 링크)] 반환."""
    return [(int(no), cat, title.strip(), BASE + href)
            for href, no, cat, title in ITEM_RE.findall(html)]


def kakao_token(**form):
    form["client_id"] = os.environ["KAKAO_REST_KEY"]
    form["client_secret"] = os.environ["KAKAO_CLIENT_SECRET"]  # 카카오 로그인 클라이언트 시크릿
    return json.loads(http("https://kauth.kakao.com/oauth/token", form))


def get_access():
    tok = kakao_token(grant_type="refresh_token", refresh_token=os.environ["KAKAO_REFRESH_TOKEN"])
    if "refresh_token" in tok:  # 만료 1달 전부터 새로 발급됨 -> 워크플로가 암호화해서 token.enc에 저장
        Path(os.environ.get("RUNNER_TEMP", "."), "new_refresh_token").write_text(tok["refresh_token"])
    return tok["access_token"]


def send(access, text, link):
    template = {"object_type": "text", "text": text[:200],
                "link": {"web_url": link, "mobile_web_url": link}, "button_title": "공지 보기"}
    http("https://kapi.kakao.com/v1/api/talk/friends/message/default/send",
         {"receiver_uuids": json.dumps([os.environ["KAKAO_FRIEND_UUID"]]),
          "template_object": json.dumps(template, ensure_ascii=False)},
         {"Authorization": f"Bearer {access}"})


def fingerprint(title, html):
    """제목 + 본문(news-text ~ 목록 스크립트 전) 해시. 푸터 등 매번 바뀌는 부분은 제외."""
    body = html.split('class="news-text">', 1)[-1].split("<script", 1)[0]
    if body == html:
        sys.exit("본문을 못 찾음: 사이트 구조가 바뀐 듯")
    return hashlib.sha256((title + body).encode()).hexdigest()[:16]


def main():
    if os.environ.get("KEEPALIVE"):  # 하루 1번: 공지가 없어도 토큰 갱신 기회 확보
        get_access()
        return

    items = parse(http(NEWS_URL))
    if not items:
        sys.exit("공지 목록을 못 찾음: 사이트 구조가 바뀐 듯")  # 워크플로 실패 -> GitHub가 메일로 알려줌

    if STATE.exists():
        state = json.loads(STATE.read_text())
    elif OLD_STATE.exists():  # 예전 last_seen.txt에서 이전
        state = {"last": int(OLD_STATE.read_text()), "hash": {}}
        OLD_STATE.unlink()
    else:  # 첫 실행: 기존 글로 알림 폭탄 방지
        state = {"last": max(i[0] for i in items), "hash": {}}

    old_hash, new_hash = state["hash"], {}
    access = None
    try:
        # ponytail: 목록 첫 페이지의 알림 대상 글(~10개)을 5분마다 전부 다시 받음. 부담되면 최신 N개로 줄일 것
        for no, cat, title, link in sorted(items):
            if cat not in CATEGORIES:
                state["last"] = max(state["last"], no)
                continue
            h = fingerprint(title, http(link))
            if no > state["last"]:
                msg = f"[클로저스 {cat}]\n{title}"
            elif str(no) in old_hash and old_hash[str(no)] != h:
                msg = f"[클로저스 {cat} 수정]\n{title}"
            else:
                msg = None  # 변화 없음, 또는 처음 기록하는 기존 글
            if msg:
                access = access or get_access()
                send(access, msg, link)
            new_hash[str(no)] = h  # 보낸 것까지만 저장 -> 실패하면 다음 실행 때 재시도
            state["last"] = max(state["last"], no)
    finally:
        # 이번에 못 본 글의 해시는 유지(실패 시 재시도용), 목록에서 빠진 글은 정리
        on_page = {str(i[0]) for i in items}
        state["hash"] = {k: v for k, v in {**old_hash, **new_hash}.items() if k in on_page}
        STATE.write_text(json.dumps(state, indent=1))


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--auth":
        print(kakao_token(grant_type="authorization_code", redirect_uri=REDIRECT_URI, code=sys.argv[2]))
    else:
        main()
