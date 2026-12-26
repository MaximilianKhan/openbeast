# Modified for OpenBeast: output paths changed from a claude.ai directory to OUT_DIR
# (first argument) or a new private temp directory.
from playwright.sync_api import sync_playwright
import os
import sys
import tempfile

# Output goes to OUT_DIR (first argument) or a new private temp directory,
# never a fixed shared /tmp name.
out_dir = sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp(prefix='webapp-')
os.makedirs(out_dir, exist_ok=True)

# Example: Automating interaction with static HTML files using file:// URLs

html_file_path = os.path.abspath('path/to/your/file.html')
file_url = f'file://{html_file_path}'

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page(viewport={'width': 1920, 'height': 1080})

    # Navigate to local HTML file
    page.goto(file_url)

    # Take screenshot
    page.screenshot(path=os.path.join(out_dir, 'static_page.png'), full_page=True)

    # Interact with elements
    page.click('text=Click Me')
    page.fill('#name', 'John Doe')
    page.fill('#email', 'john@example.com')

    # Submit form
    page.click('button[type="submit"]')
    page.wait_for_timeout(500)

    # Take final screenshot
    page.screenshot(path=os.path.join(out_dir, 'after_submit.png'), full_page=True)

    browser.close()

print(f"Static HTML automation completed! Screenshots in {out_dir}")
