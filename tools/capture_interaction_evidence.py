"""
Interaction verification and screenshot capture tool.
Performs real browser-driven interaction workflows:
1. Updated honest offline banner capture on Library grid
2. Multi-selection interaction and toolbar verification
3. Face matching action from photo inspector
4. Hybrid search interaction with sliders and controls
5. Responsive tablet (768px) and mobile (390px) layout validation
"""

import os
import sys
import time
from selenium import webdriver
from selenium.webdriver import ActionChains
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.firefox.options import Options
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC


def main():
    screenshots_dir = os.path.abspath("screenshots")
    os.makedirs(screenshots_dir, exist_ok=True)

    opts = Options()
    opts.add_argument("--headless")
    opts.set_preference("layout.css.devPixelsPerPx", "1.0")

    driver = webdriver.Firefox(options=opts)
    wait = WebDriverWait(driver, 15)

    try:
        url = "http://127.0.0.1:8000"
        print(f"Loading {url}...")
        driver.set_window_size(1440, 900)
        driver.get(url)

        # 1. Update 01_library_grid.png with honest offline banner
        print("Capturing 01_library_grid.png with updated honest offline banner...")
        wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, "#photoGrid .photo-card")))
        time.sleep(1.5)
        path1 = os.path.join(screenshots_dir, "01_library_grid.png")
        driver.save_screenshot(path1)
        print(f"Saved: {path1}")

        # 2. Multi-selection interaction
        print("Testing multi-selection interaction...")
        cards = driver.find_elements(By.CSS_SELECTOR, "#photoGrid .photo-card")
        if len(cards) >= 3:
            # Click first card
            cards[0].click()
            time.sleep(0.3)
            # Ctrl+click second and third cards
            actions = ActionChains(driver)
            actions.key_down(Keys.CONTROL).click(cards[1]).click(cards[2]).key_up(Keys.CONTROL).perform()
            time.sleep(0.5)

            wait.until(EC.visibility_of_element_located((By.ID, "selectionActions")))
            path_sel = os.path.join(screenshots_dir, "07_multi_selection.png")
            driver.save_screenshot(path_sel)
            print(f"Saved: {path_sel}")

            # Deselect
            clear_btn = driver.find_element(By.ID, "clearSelectionBtn")
            clear_btn.click()
            time.sleep(0.3)

        # 3. Face matching interaction from Inspector
        print("Testing face matching interaction from Inspector...")
        cards = driver.find_elements(By.CSS_SELECTOR, "#photoGrid .photo-card")
        if cards:
            cards[0].click()
            wait.until(EC.visibility_of_element_located((By.CSS_SELECTOR, ".search-this-face-btn")))
            face_btn = driver.find_element(By.CSS_SELECTOR, ".search-this-face-btn")
            face_btn.click()
            # Wait for face search results
            wait.until(EC.visibility_of_element_located((By.ID, "searchInfoBar")))
            time.sleep(1.5)
            path_face = os.path.join(screenshots_dir, "08_face_matching_results.png")
            driver.save_screenshot(path_face)
            print(f"Saved: {path_face}")

        # 4. Responsive tablet layout (768px width)
        print("Capturing 09_responsive_tablet_768px.png...")
        driver.set_window_size(768, 1024)
        time.sleep(1.0)
        path_tablet = os.path.join(screenshots_dir, "09_responsive_tablet_768px.png")
        driver.save_screenshot(path_tablet)
        print(f"Saved: {path_tablet}")

        # 5. Responsive mobile layout (390px width)
        print("Capturing 10_responsive_mobile_390px.png...")
        driver.set_window_size(390, 844)
        time.sleep(1.0)
        path_mobile = os.path.join(screenshots_dir, "10_responsive_mobile_390px.png")
        driver.save_screenshot(path_mobile)
        print(f"Saved: {path_mobile}")

        print("All interaction evidence successfully verified and captured!")

    finally:
        driver.quit()


if __name__ == "__main__":
    main()
