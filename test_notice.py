from notice import parse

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
print("ok")
