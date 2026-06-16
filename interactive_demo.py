"""
대화형 AI 브라우저 데모
URL과 작업을 반복해서 입력할 수 있는 대화형 인터페이스
"""

from ai_browser import run, MODEL_NAME

EXAMPLES = [
    ("https://www.google.com",  "검색창에 'Python AI 자동화'를 입력하고 검색 버튼을 클릭해줘"),
    ("https://www.naver.com",   "검색창에 '오늘 날씨'를 입력하고 검색해줘"),
    ("https://www.wikipedia.org", "검색창에 'Artificial Intelligence'를 입력하고 검색해줘"),
]


def main():
    print("=" * 60)
    print("  AI 브라우저 자동화 - 대화형 모드")
    print(f"  모델: {MODEL_NAME}")
    print("=" * 60)
    print("\n예시 작업:")
    for i, (url, task) in enumerate(EXAMPLES, 1):
        print(f"  {i}. URL: {url}")
        print(f"     작업: {task}")

    print("\n" + "-" * 60)

    while True:
        print("\n[메뉴]")
        print("  1-3: 위 예시 실행")
        print("  4  : 직접 입력")
        print("  q  : 종료")

        choice = input("\n선택: ").strip().lower()

        if choice == "q":
            print("종료합니다.")
            break

        if choice in ("1", "2", "3"):
            url, task = EXAMPLES[int(choice) - 1]
        elif choice == "4":
            url  = input("URL 입력: ").strip()
            task = input("작업 입력: ").strip()
            if not url or not task:
                print("URL과 작업을 모두 입력해주세요.")
                continue
        else:
            print("잘못된 선택입니다.")
            continue

        headless_yn = input("헤드리스 모드? (창 없이 실행) [y/N]: ").strip().lower()
        headless = headless_yn == "y"

        try:
            run(url=url, task=task, headless=headless)
        except KeyboardInterrupt:
            print("\n[중단] 사용자가 작업을 중단했습니다.")


if __name__ == "__main__":
    main()
