# Modified for OpenBeast: output path changed from a claude.ai directory to OUT_DIR
# (first argument) or a new private temp directory.
from playwright.sync_api import sync_playwright
import os
import sys
import tempfile

# Output goes to OUT_DIR (first argument) or a new private temp directory,
# never a fixed shared /tmp name.
out_dir = sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp(prefix='webapp-')
os.makedirs(out_dir, exist_ok=True)

# Example: Capturing console logs during browser automation

url = 'http://localhost:5173'  # Replace with your URL

console_logs = []

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page(viewport={'width': 1920, 'height': 1080})

    # Set up console log capture
    def handle_console_message(msg):
        console_logs.append(f"[{msg.type}] {msg.text}")
        print(f"Console: [{msg.type}] {msg.text}")

    page.on("console", handle_console_message)

    # Navigate to page
    page.goto(url)
    page.wait_for_load_state('networkidle')

    # Interact with the page (triggers console logs)
    page.click('text=Dashboard')
    page.wait_for_timeout(1000)

    browser.close()

# Save console logs to file
log_path = os.path.join(out_dir, 'console.log')
with open(log_path, 'w') as f:
    f.write('\n'.join(console_logs))

print(f"\nCaptured {len(console_logs)} console messages")
print(f"Logs saved to: {log_path}")
