"""
Headless browser screenshot capture tool for MyMulMe Desktop Web Interface.
Captures screenshots across all key user workflows:
1. Library photo grid with pagination and counts
2. Photo Inspector with metadata, tags, and face details
3. Semantic AI search with query and score badges
4. Hybrid & Face search controls with weight balancing slider
5. Indexing Engine with 48-node distributed telemetry map
6. System Diagnostics hardware & database status table
"""

import os
import sys
import time
from selenium import webdriver
from selenium.webdriver.common.by import By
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
    driver.set_window_size(1440, 900)

    try:
        url = "http://127.0.0.1:8000"
        print(f"Loading {url}...")
        driver.get(url)

        wait = WebDriverWait(driver, 15)

        # 1. Library Grid View
        print("Capturing 01_library_grid.png...")
        wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, "#photoGrid .photo-card")))
        # Give thumbnails a moment to render
        time.sleep(1.5)
        path1 = os.path.join(screenshots_dir, "01_library_grid.png")
        driver.save_screenshot(path1)
        print(f"Saved: {path1}")

        # 2. Photo Inspector View
        print("Capturing 02_photo_inspector.png...")
        cards = driver.find_elements(By.CSS_SELECTOR, "#photoGrid .photo-card")
        if cards:
            cards[0].click()
            wait.until(EC.visibility_of_element_located((By.ID, "inspectorDetails")))
            time.sleep(1.0)
        path2 = os.path.join(screenshots_dir, "02_photo_inspector.png")
        driver.save_screenshot(path2)
        print(f"Saved: {path2}")

        # 3. Semantic Search View
        print("Capturing 03_semantic_search.png...")
        semantic_nav = driver.find_element(By.CSS_SELECTOR, '.nav-item[data-view="semantic"]')
        semantic_nav.click()
        wait.until(EC.visibility_of_element_located((By.ID, "semanticSearchForm")))
        query_input = driver.find_element(By.ID, "semanticQueryInput")
        query_input.clear()
        query_input.send_keys("outdoor landscape")
        search_btn = driver.find_element(By.ID, "runSemanticSearchBtn")
        search_btn.click()
        # Wait for search results
        wait.until(EC.visibility_of_element_located((By.ID, "searchInfoBar")))
        time.sleep(1.5)
        path3 = os.path.join(screenshots_dir, "03_semantic_search.png")
        driver.save_screenshot(path3)
        print(f"Saved: {path3}")

        # 4. Hybrid & Face Search View
        print("Capturing 04_hybrid_search.png...")
        hybrid_nav = driver.find_element(By.CSS_SELECTOR, '.nav-item[data-view="hybrid"]')
        hybrid_nav.click()
        wait.until(EC.visibility_of_element_located((By.ID, "hybridSearchForm")))
        hybrid_input = driver.find_element(By.ID, "hybridQueryInput")
        hybrid_input.clear()
        hybrid_input.send_keys("person smiling outdoors")
        time.sleep(1.0)
        path4 = os.path.join(screenshots_dir, "04_hybrid_search.png")
        driver.save_screenshot(path4)
        print(f"Saved: {path4}")

        # 5. Indexing Engine Telemetry
        print("Capturing 05_indexing_telemetry.png...")
        indexing_nav = driver.find_element(By.CSS_SELECTOR, '.nav-item[data-view="indexing"]')
        indexing_nav.click()
        wait.until(EC.visibility_of_element_located((By.ID, "indexingPanel")))
        time.sleep(1.0)
        path5 = os.path.join(screenshots_dir, "05_indexing_telemetry.png")
        driver.save_screenshot(path5)
        print(f"Saved: {path5}")

        # 6. System Diagnostics View
        print("Capturing 06_system_diagnostics.png...")
        diag_nav = driver.find_element(By.CSS_SELECTOR, '.nav-item[data-view="diagnostics"]')
        diag_nav.click()
        wait.until(EC.visibility_of_element_located((By.ID, "diagnosticsPanel")))
        # Wait for table rows to be loaded with content
        time.sleep(1.5)
        path6 = os.path.join(screenshots_dir, "06_system_diagnostics.png")
        driver.save_screenshot(path6)
        print(f"Saved: {path6}")

        print("All screenshots successfully captured!")

    finally:
        driver.quit()

if __name__ == "__main__":
    main()
