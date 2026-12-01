"""클로저스 새 공지 -> 카카오톡 알림 (봇 부계정이 본계정 친구에게 전송).

사용:
  python notice.py                 # 새 글 확인 후 알림 (GitHub Actions가 실행)
  python notice.py --auth CODE     # 최초 1회: 인가 코드로 refresh token 발급
환경변수: KAKAO_REST_KEY, KAKAO_CLIENT_SECRET, KAKAO_REFRESH_TOKEN(부계정), KAKAO_FRIEND_UUID(본계정)
"""
import difflib, html as html_lib, json, os, re, sys, urllib.error, urllib.parse, urllib.request
from pathlib import Path

NEWS_URL = "https://www.naddic.co.kr/ko/game/cls/news"
BASE = "https://www.naddic.co.kr"
CATEGORIES = {"공지사항", "점검", "업데이트", "GM노트"}  # 이벤트, 상품도 원하면 추가
EDIT_WATCH = 5  # 수정 여부를 확인할 최신 글 개수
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


def page_text(title, html):
    """제목 + 본문(news-text ~ 카테고리 탭 전)을 줄 단위 텍스트로. 푸터 등 매번 바뀌는 부분은 제외."""
    body = html.split('class="news-text">', 1)[-1].split("<script", 1)[0]
    body = re.split(r'<[^>]*id="myNewsListTab"', body, maxsplit=1)[0]
    if body == html:
        sys.exit("본문을 못 찾음: 사이트 구조가 바뀐 듯")
    body = re.sub(r'<img[^>]*src="[^"]*/([^"/]+)"[^>]*>', r"\n[이미지 \1]\n", body)  # 이미지 교체도 잡기
    body = re.sub(r"<br\s*/?>|</(?:p|div|li|tr|h\d)>", "\n", body, flags=re.I)
    body = html_lib.unescape(re.sub(r"<[^>]+>", "", body))
    lines = (" ".join(l.split()) for l in body.splitlines())
    return "\n".join([title, *filter(None, lines)])


def describe(old, new):
    """바뀐 부분을 사람이 읽을 줄 목록으로."""
    o, n = old.split("\n"), new.split("\n")
    out = [f"제목: {o[0]} → {n[0]}"] if o[0] != n[0] else []
    for line in difflib.unified_diff(o[1:], n[1:], lineterm="", n=0):
        if not line.startswith(("---", "+++", "@@")):
            out.append(("➖ " if line[0] == "-" else "➕ ") + line[1:])
    return out


def chunks(lines, size=190, limit=4):
    """카톡 텍스트 200자 제한에 맞춰 묶기. 너무 많으면 limit개에서 자름."""
    msgs, cur = [], ""
    for line in lines:
        line = line if len(line) <= size else line[:size - 1] + "…"
        if cur and len(cur) + 1 + len(line) > size:
            msgs.append(cur)
            cur = line
        else:
            cur = f"{cur}\n{line}" if cur else line
    msgs += [cur] if cur else []
    if len(msgs) > limit:
        msgs = msgs[:limit - 1] + ["…변경이 더 있어요. 공지에서 확인하세요."]
    return msgs


def main():
    if os.environ.get("KEEPALIVE"):  # 하루 1번: 공지가 없어도 토큰 갱신 기회 확보
        get_access()
        return

    items = parse(http(NEWS_URL))
    if not items:
        sys.exit("공지 목록을 못 찾음: 사이트 구조가 바뀐 듯")  # 워크플로 실패 -> GitHub가 메일로 알려줌

    if STATE.exists():
        state = json.loads(STATE.read_text(encoding="utf-8"))
    elif OLD_STATE.exists():  # 예전 last_seen.txt에서 이전
        state = {"last": int(OLD_STATE.read_text()), "hash": {}}
        OLD_STATE.unlink()
    else:  # 첫 실행: 기존 글로 알림 폭탄 방지
        state = {"last": max(i[0] for i in items), "hash": {}}

    state.pop("hash", None)  # 예전 형식(해시) 정리 -> 첫 실행 때 텍스트로 조용히 다시 기록
    old_text, new_text = state.get("text", {}), {}
    access = None
    try:
        # 1분마다 돌아서 사이트 부담을 줄이려고, 수정 확인은 최신 EDIT_WATCH개만 (새 글은 항상 확인)
        recent = sorted(i[0] for i in items if i[1] in CATEGORIES)[-EDIT_WATCH:]
        for no, cat, title, link in sorted(items):
            if cat not in CATEGORIES or (no <= state["last"] and no not in recent):
                state["last"] = max(state["last"], no)
                continue
            text = page_text(title, http(link))
            prev = old_text.get(str(no))
            if no > state["last"]:
                msgs = [f"[클로저스 {cat}]\n{title}"]
            elif prev is not None and prev != text:
                msgs = [f"[클로저스 {cat} 수정]\n{title}"]
                details = chunks(describe(prev, text))
                msgs += [f"수정 내용 ({i}/{len(details)})\n{d}" for i, d in enumerate(details, 1)]
            else:
                msgs = []  # 변화 없음, 또는 처음 기록하는 기존 글
            for m in msgs:
                access = access or get_access()
                send(access, m, link)
            new_text[str(no)] = text  # 보낸 것까지만 저장 -> 실패하면 다음 실행 때 재시도
            state["last"] = max(state["last"], no)
    finally:
        # 이번에 못 본 글은 유지(실패 시 재시도용), 목록에서 빠진 글은 정리
        on_page = {str(i[0]) for i in items}
        state["text"] = {k: v for k, v in {**old_text, **new_text}.items() if k in on_page}
        STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--auth":
        print(kakao_token(grant_type="authorization_code", redirect_uri=REDIRECT_URI, code=sys.argv[2]))
    else:
        try:
            main()
        except (urllib.error.URLError, TimeoutError) as e:  # HTTPError 포함
            if isinstance(e, urllib.error.HTTPError) and e.code < 500:
                raise  # 4xx(토큰 만료 등)는 진짜 문제 -> 실패 메일
            print("일시적 오류, 다음 실행 때 재시도:", e)  # 5xx/타임아웃은 1분 뒤 다시 돌므로 조용히 넘김
