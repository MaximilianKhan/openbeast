# Modified for OpenBeast: screenshot goes to OUT_DIR (first argument) or a new
# private temp directory instead of a fixed /tmp name.
from playwright.sync_api import sync_playwright
import os
import sys
import tempfile

# Output goes to OUT_DIR (first argument) or a new private temp directory,
# never a fixed shared /tmp name.
out_dir = sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp(prefix='webapp-')
os.makedirs(out_dir, exist_ok=True)

# Example: Discovering buttons and other elements on a page

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page()

    # Navigate to page and wait for it to fully load
    page.goto('http://localhost:5173')
    page.wait_for_load_state('networkidle')

    # Discover all buttons on the page
    buttons = page.locator('button').all()
    print(f"Found {len(buttons)} buttons:")
    for i, button in enumerate(buttons):
        text = button.inner_text() if button.is_visible() else "[hidden]"
        print(f"  [{i}] {text}")

    # Discover links
    links = page.locator('a[href]').all()
    print(f"\nFound {len(links)} links:")
    for link in links[:5]:  # Show first 5
        text = link.inner_text().strip()
        href = link.get_attribute('href')
        print(f"  - {text} -> {href}")

    # Discover input fields
    inputs = page.locator('input, textarea, select').all()
    print(f"\nFound {len(inputs)} input fields:")
    for input_elem in inputs:
        name = input_elem.get_attribute('name') or input_elem.get_attribute('id') or "[unnamed]"
        input_type = input_elem.get_attribute('type') or 'text'
        print(f"  - {name} ({input_type})")

    # Take screenshot for visual reference
    shot = os.path.join(out_dir, 'page_discovery.png')
    page.screenshot(path=shot, full_page=True)
    print(f"\nScreenshot saved to {shot}")

    browser.close()
