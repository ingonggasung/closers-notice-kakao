"""클로저스 새 공지 -> 카카오톡 알림 (봇 부계정이 본계정 친구에게 전송).

사용:
  python notice.py                 # 새 글 확인 후 알림 (GitHub Actions가 실행)
  python notice.py --auth CODE     # 최초 1회: 인가 코드로 refresh token 발급
환경변수: KAKAO_REST_KEY, KAKAO_CLIENT_SECRET, KAKAO_REFRESH_TOKEN(부계정), KAKAO_FRIEND_UUID(본계정)
"""
import json, os, re, sys, urllib.parse, urllib.request
from pathlib import Path

NEWS_URL = "https://www.naddic.co.kr/ko/game/cls/news"
BASE = "https://www.naddic.co.kr"
CATEGORIES = {"공지사항", "점검", "업데이트", "GM노트"}  # 이벤트, 상품도 원하면 추가
REDIRECT_URI = "https://localhost"
STATE = Path(__file__).with_name("last_seen.txt")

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


def main():
    if os.environ.get("KEEPALIVE"):  # 하루 1번: 공지가 없어도 토큰 갱신 기회 확보
        get_access()
        return

    items = parse(http(NEWS_URL))
    if not items:
        sys.exit("공지 목록을 못 찾음: 사이트 구조가 바뀐 듯")  # 워크플로 실패 -> GitHub가 메일로 알려줌

    if not STATE.exists():  # 첫 실행: 기존 글로 알림 폭탄 방지
        STATE.write_text(str(max(i[0] for i in items)))
        return

    last = int(STATE.read_text())
    new = sorted(i for i in items if i[0] > last)
    if not new:
        return

    access = get_access()
    try:
        for no, cat, title, link in new:
            if cat in CATEGORIES:
                send(access,f"[클로저스 {cat}]\n{title}", link)
            last = no  # 보낸 것까지만 저장 -> 실패하면 다음 실행 때 재시도
    finally:
        STATE.write_text(str(last))


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--auth":
        print(kakao_token(grant_type="authorization_code", redirect_uri=REDIRECT_URI, code=sys.argv[2]))
    else:
        main()
