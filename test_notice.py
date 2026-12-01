import json, tempfile
from pathlib import Path
import notice
from notice import parse, page_text, chunks

html = '''
<a class="tag-check col-lg-2" href="/ko/game/cls/system/detail?contentNo=1417">[점검]</a>
                        <a class="tit col-lg-9" href="/ko/game/cls/system/detail?contentNo=1417">12월 3일 정기 점검 안내</a>
<a class="tag-announce col-lg-2" href="/ko/game/cls/notice/detail?contentNo=1412">[공지사항]</a>
<a class="tit col-lg-9" href="/ko/game/cls/notice/detail?contentNo=1412">업데이트 후 현상 안내</a>
'''
assert parse(html) == [
    (1417, "점검", "12월 3일 정기 점검 안내", "https://www.naddic.co.kr/ko/game/cls/system/detail?contentNo=1417"),
    (1412, "공지사항", "업데이트 후 현상 안내", "https://www.naddic.co.kr/ko/game/cls/notice/detail?contentNo=1412"),
], parse(html)

# 본문만 비교: 푸터(이메일 보호 코드)가 바뀌어도 같은 텍스트
page = lambda body, footer="a": f'<h2>x</h2><div class="news-text">{body}</div><ul id="myNewsListTab">탭</ul><script>x</script><footer>{footer}</footer>'
assert page_text("t", page("<p>본문&nbsp; 1</p><p><img src=\"//i.co/a/1.png\" /></p>")) == "t\n본문 1\n[이미지 1.png]"
assert page_text("t", page("본문")) == page_text("t", page("본문", "b"))

# 긴 변경은 200자 이하 메시지 최대 4개로
long = chunks(["가" * 150] * 10)
assert len(long) == 4 and all(len(m) <= 200 for m in long) and long[-1].startswith("…")

# main(): 첫 실행 무알림 -> 변화 없음 무알림 -> 본문 수정 알림(+수정 내용) -> 새 글 알림
sent, site = [], {"list": html, "1417": page("점검"), "1412": page("<p>점검 시간: 10시~12시</p><p>보상 지급</p>")}
notice.http = lambda url, *a: site["list"] if url == notice.NEWS_URL else site[url.rsplit("=", 1)[1]]
notice.send = lambda access, text, link: sent.append(text)
notice.get_access = lambda: "tok"
notice.STATE = Path(tempfile.mkdtemp(), "state.json")
notice.OLD_STATE = notice.STATE.with_name("last_seen.txt")
notice.OLD_STATE.write_text("1417")

notice.main(); assert sent == [] and not notice.OLD_STATE.exists()
notice.main(); assert sent == []
site["1412"] = page("<p>점검 시간: 10시~14시</p><p>보상 지급</p>")
notice.main(); assert sent == ["[클로저스 공지사항 수정]\n업데이트 후 현상 안내",
                               "수정 내용 (1/1)\n➖ 점검 시간: 10시~12시\n➕ 점검 시간: 10시~14시"], sent
notice.main(); assert len(sent) == 2
site["list"] = html.replace("1417", "1420")
site["1420"] = page("새 점검")
notice.main(); assert sent[-1] == "[클로저스 점검]\n12월 3일 정기 점검 안내", sent
assert json.loads(notice.STATE.read_text(encoding="utf-8"))["last"] == 1420
print("ok")
