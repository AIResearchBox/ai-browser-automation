"""
AI Browser Automation
로컬 Gemma4:26b 모델을 사용하여 웹 브라우저를 제어하는 프로그램

사용법:
    python ai_browser.py --url <URL> --task "<작업 설명>"
    python ai_browser.py --url https://www.google.com --task "검색창에 'AI 뉴스' 를 입력하고 검색 버튼을 클릭해줘"
"""

import argparse
import base64
import json
import re
import sys
import time
from io import BytesIO
from pathlib import Path

import requests
from PIL import Image
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

# ─── 설정 ────────────────────────────────────────────────────────────────────
OLLAMA_URL   = "http://localhost:11434"
MODEL_NAME   = "gemma4:26b"
SCREENSHOT_DIR = Path("screenshots")
SCREENSHOT_DIR.mkdir(exist_ok=True)


# ─── Ollama API ───────────────────────────────────────────────────────────────

def ask_ai(prompt: str, image_b64: str | None = None) -> str:
    """Gemma4:26b 모델에 질문하고 응답을 반환합니다."""
    payload: dict = {
        "model": MODEL_NAME,
        "prompt": prompt,
        "stream": False,
        "options": {"temperature": 0.1},
    }
    if image_b64:
        payload["images"] = [image_b64]

    try:
        resp = requests.post(
            f"{OLLAMA_URL}/api/generate",
            json=payload,
            timeout=300,
        )
        resp.raise_for_status()
        return resp.json().get("response", "").strip()
    except requests.exceptions.RequestException as e:
        print(f"[오류] Ollama API 호출 실패: {e}")
        sys.exit(1)


# ─── 스크린샷 ─────────────────────────────────────────────────────────────────

def take_screenshot(driver: webdriver.Chrome, name: str = "screenshot") -> tuple[str, Image.Image]:
    """브라우저 스크린샷을 찍고 base64 문자열과 PIL Image를 반환합니다."""
    png_bytes = driver.get_screenshot_as_png()
    img = Image.open(BytesIO(png_bytes))

    save_path = SCREENSHOT_DIR / f"{name}.png"
    img.save(save_path)
    print(f"[스크린샷] 저장됨: {save_path} (원본 크기: {img.size})")

    # AI 전송용: 너비 960px 로 축소해 토큰 절약
    max_w = 960
    if img.width > max_w:
        ratio = max_w / img.width
        small = img.resize((max_w, int(img.height * ratio)), Image.LANCZOS)
    else:
        small = img

    buf = BytesIO()
    small.save(buf, format="PNG", optimize=True)
    b64 = base64.b64encode(buf.getvalue()).decode("utf-8")
    print(f"[스크린샷] AI 전송 크기: {small.size}, b64 길이: {len(b64)}")
    return b64, img


# ─── AI 응답 파싱 ──────────────────────────────────────────────────────────────

def extract_json_block(text: str) -> dict | None:
    """AI 응답에서 JSON 블록을 추출합니다."""
    # ```json ... ``` 블록 우선
    match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group(1))
        except json.JSONDecodeError:
            pass

    # 중괄호 JSON 직접 탐색
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group(0))
        except json.JSONDecodeError:
            pass

    return None


# ─── 브라우저 셋업 ─────────────────────────────────────────────────────────────

def create_driver(headless: bool = False) -> webdriver.Chrome:
    """Chrome WebDriver를 생성합니다."""
    opts = Options()
    if headless:
        opts.add_argument("--headless=new")
    opts.add_argument("--window-size=1280,900")
    opts.add_argument("--disable-blink-features=AutomationControlled")
    opts.add_experimental_option("excludeSwitches", ["enable-automation"])
    opts.add_experimental_option("useAutomationExtension", False)
    driver = webdriver.Chrome(options=opts)
    driver.implicitly_wait(5)
    return driver


# ─── AI 기반 요소 탐색 ─────────────────────────────────────────────────────────

ANALYSIS_PROMPT = """당신은 웹 페이지 UI 자동화 전문가입니다.
다음 웹 페이지 스크린샷과 HTML 소스를 분석하여 사용자 요청을 수행하기 위한 단계별 액션을 JSON으로 반환해주세요.

사용자 요청: {task}

HTML 소스 (처음 8000자):
{html}

액션 형식 (actions 배열):
- type: "click" | "type" | "clear_and_type" | "press_key" | "wait"
- selector_type: "css" | "xpath" | "id" | "name" | "link_text" | "partial_link_text"
- selector: 실제 선택자 값
- value: (type/clear_and_type/press_key 에서만) 입력할 텍스트 또는 키 이름 (Enter, Tab 등)
- description: 이 단계의 설명

반드시 아래 JSON 형식으로만 응답하세요:
```json
{{
  "analysis": "페이지 분석 내용",
  "actions": [
    {{
      "type": "clear_and_type",
      "selector_type": "css",
      "selector": "input[name='q']",
      "value": "검색어",
      "description": "검색창에 텍스트 입력"
    }},
    {{
      "type": "click",
      "selector_type": "css",
      "selector": "button[type='submit']",
      "description": "검색 버튼 클릭"
    }}
  ]
}}
```"""


def analyze_page_and_plan(driver: webdriver.Chrome, task: str) -> dict | None:
    """페이지를 분석하고 AI에게 액션 플랜을 요청합니다."""
    print(f"\n[AI 분석] 페이지 분석 중... (모델: {MODEL_NAME})")

    b64, _ = take_screenshot(driver, "before_action")
    html = driver.page_source[:4000]

    prompt = ANALYSIS_PROMPT.format(task=task, html=html)
    response = ask_ai(prompt, image_b64=b64)

    print(f"\n[AI 응답]\n{response}\n")

    plan = extract_json_block(response)
    if not plan:
        print("[경고] AI 응답에서 JSON을 파싱할 수 없습니다. 재시도...")
        # JSON 없이 텍스트 응답만 온 경우 단순 재요청
        retry_prompt = (
            "위 응답을 순수 JSON 형식으로만 다시 작성해주세요. "
            "마크다운이나 설명 없이 { ... } 형태의 JSON만 출력하세요."
        )
        response2 = ask_ai(retry_prompt)
        plan = extract_json_block(response2)

    return plan


# ─── 액션 실행 ────────────────────────────────────────────────────────────────

SELECTOR_MAP = {
    "css":              By.CSS_SELECTOR,
    "xpath":            By.XPATH,
    "id":               By.ID,
    "name":             By.NAME,
    "link_text":        By.LINK_TEXT,
    "partial_link_text": By.PARTIAL_LINK_TEXT,
    "tag":              By.TAG_NAME,
    "class":            By.CLASS_NAME,
}

KEY_MAP = {
    "enter": Keys.ENTER,
    "tab":   Keys.TAB,
    "esc":   Keys.ESCAPE,
    "space": Keys.SPACE,
    "backspace": Keys.BACKSPACE,
}


def find_element_safe(driver, selector_type: str, selector: str):
    """요소를 안전하게 찾습니다. 실패 시 None 반환."""
    by = SELECTOR_MAP.get(selector_type.lower(), By.CSS_SELECTOR)
    try:
        wait = WebDriverWait(driver, 8)
        return wait.until(EC.presence_of_element_located((by, selector)))
    except Exception:
        # fallback: implicitly_wait 으로 한 번 더 시도
        try:
            return driver.find_element(by, selector)
        except Exception:
            return None


def normalize_action(action: dict) -> dict:
    """AI가 다양한 키 이름을 사용할 수 있으므로 표준 형식으로 정규화합니다."""
    # type 필드: "action", "type" 둘 다 허용
    if "type" not in action and "action" in action:
        action = dict(action)
        raw = action.pop("action")
        # AI가 "press" → "press_key", "input" → "clear_and_type" 등 변형할 수 있음
        mapping = {"press": "press_key", "input": "clear_and_type", "fill": "clear_and_type", "enter": "press_key"}
        action["type"] = mapping.get(raw.lower(), raw.lower())

    # value 필드: "text", "input", "key" 등 허용
    if "value" not in action:
        for alias in ("text", "input", "key", "content"):
            if alias in action:
                action = dict(action)
                action["value"] = action.pop(alias)
                break

    return action


def execute_actions(driver: webdriver.Chrome, actions: list[dict]) -> bool:
    """AI가 계획한 액션 목록을 순서대로 실행합니다."""
    success = True
    for i, action in enumerate(actions, 1):
        action   = normalize_action(action)
        atype    = action.get("type", "").lower()
        sel_type = action.get("selector_type", "css")
        selector = action.get("selector", "")
        value    = action.get("value", "")
        desc     = action.get("description", f"액션 {i}")

        print(f"  [{i}/{len(actions)}] {desc}")
        print(f"       type={atype}, selector=({sel_type}) {selector!r}, value={value!r}")

        if atype == "wait":
            secs = float(value) if value else 1.0
            time.sleep(secs)
            continue

        element = find_element_safe(driver, sel_type, selector)
        if element is None:
            print(f"  [실패] 요소를 찾을 수 없습니다: ({sel_type}) {selector!r}")
            success = False
            continue

        try:
            # 요소가 보이도록 스크롤
            driver.execute_script("arguments[0].scrollIntoView({block:'center'});", element)
            time.sleep(0.3)

            if atype == "click":
                element.click()
                print("       → 클릭 완료")

            elif atype == "type":
                element.send_keys(value)
                print(f"       → 입력 완료: {value!r}")

            elif atype == "clear_and_type":
                element.clear()
                time.sleep(0.2)
                element.send_keys(value)
                print(f"       → 초기화 후 입력 완료: {value!r}")

            elif atype == "press_key":
                key = KEY_MAP.get(value.lower(), value)
                element.send_keys(key)
                print(f"       → 키 입력: {value!r}")

            else:
                print(f"  [경고] 알 수 없는 액션 타입: {atype!r}")

            time.sleep(0.5)

        except Exception as e:
            print(f"  [오류] 액션 실행 실패: {e}")
            success = False

    return success


# ─── 결과 검증 ────────────────────────────────────────────────────────────────

def verify_result(driver: webdriver.Chrome, task: str) -> str:
    """작업 완료 후 결과를 AI로 검증합니다."""
    print("\n[검증] 결과 확인 중...")
    b64, _ = take_screenshot(driver, "after_action")

    prompt = (
        f"웹 페이지 스크린샷을 보고 다음 작업이 성공적으로 완료되었는지 확인해주세요.\n"
        f"작업: {task}\n\n"
        f"현재 페이지 URL: {driver.current_url}\n"
        f"현재 페이지 타이틀: {driver.title}\n\n"
        f"2-3문장으로 결과를 설명해주세요."
    )
    return ask_ai(prompt, image_b64=b64)


# ─── 메인 ─────────────────────────────────────────────────────────────────────

def run(url: str, task: str, headless: bool = False, max_retries: int = 2):
    print("=" * 60)
    print(f"  AI 브라우저 자동화")
    print(f"  모델  : {MODEL_NAME}")
    print(f"  URL   : {url}")
    print(f"  작업  : {task}")
    print("=" * 60)

    driver = create_driver(headless=headless)

    try:
        print(f"\n[브라우저] {url} 로 이동 중...")
        driver.get(url)
        time.sleep(2)
        print(f"  타이틀: {driver.title}")

        for attempt in range(1, max_retries + 1):
            print(f"\n[시도 {attempt}/{max_retries}] AI에게 액션 플랜 요청...")
            plan = analyze_page_and_plan(driver, task)

            if not plan or not plan.get("actions"):
                print("[오류] AI가 유효한 플랜을 생성하지 못했습니다.")
                continue

            print(f"\n[플랜] {plan.get('analysis', '분석 없음')}")
            print(f"  총 {len(plan['actions'])}개 액션 예정\n")

            ok = execute_actions(driver, plan["actions"])
            if ok:
                break
            print(f"\n[재시도] 일부 액션 실패, 페이지 상태 재분석...")
            time.sleep(1)

        # 결과 검증
        time.sleep(1)
        result = verify_result(driver, task)
        print(f"\n[결과]\n{result}")

        if not headless and sys.stdin.isatty():
            input("\n계속하려면 Enter를 누르세요... (브라우저 종료)")

    finally:
        driver.quit()
        print("\n[완료] 브라우저 종료됨")


def main():
    parser = argparse.ArgumentParser(
        description="로컬 AI(Gemma4:26b)를 사용한 웹 브라우저 자동화",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
예시:
  python ai_browser.py --url https://www.google.com --task "검색창에 'AI 최신 뉴스'를 입력하고 검색 버튼을 클릭해줘"
  python ai_browser.py --url https://www.naver.com --task "검색창에 '날씨'를 입력하고 엔터를 눌러줘"
  python ai_browser.py --url https://github.com/login --task "username 칸에 'testuser'를 입력해줘" --headless
        """,
    )
    parser.add_argument("--url",      required=True, help="접속할 웹페이지 URL")
    parser.add_argument("--task",     required=True, help="수행할 작업 설명 (한국어/영어 모두 가능)")
    parser.add_argument("--headless", action="store_true", help="헤드리스 모드 (창 없이 실행)")
    parser.add_argument("--retries",  type=int, default=2, help="최대 재시도 횟수 (기본: 2)")

    args = parser.parse_args()
    run(url=args.url, task=args.task, headless=args.headless, max_retries=args.retries)


if __name__ == "__main__":
    main()
