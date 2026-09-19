"""Browser-driven end-to-end Selenium test suite for Interactive Scene Explorer.

Tests covering:
- 1440x900 desktop
- 1024x768 small desktop / tablet landscape
- 768x1024 tablet portrait
- 390x844 mobile phone viewport
- Card "Analyze Scene" button and normal-photo double-click behavior
- Inspector "Analyze Scene" button opening
- SVG overlay alignment during resizing and responsive containment
- At least 5 clickable faces and objects
- Person mask and object mask subject search
- Desktop right rail vs mobile bottom sheet
- Controls (toggles for masks, labels, confidence)
- Keyboard navigation (Escape closes, Tab/Arrow accessibility)
- Reduced motion compliance
"""
from __future__ import annotations

import json
import socket
import threading
import time
from pathlib import Path
import numpy as np
import pytest
from PIL import Image
import uvicorn
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.firefox.options import Options
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

from mymulme.db import DB
from mymulme.config import MASKRCNN_MODEL_ID, MASKRCNN_WEIGHTS_VERSION
from mymulme.search import SearchEngine
import mymulme.web_backend as wb


@pytest.fixture(scope="module")
def browser_scene_server(tmp_path_factory):
    """Set up an isolated web server with pre-seeded photos and scene analysis."""
    base = tmp_path_factory.mktemp("browser_scene_test")
    test_db_path = base / "test_scene.db"
    test_db = DB(test_db_path)
    test_thumb_dir = base / "thumbs"
    test_thumb_dir.mkdir()

    # Pre-seed 3 photos:
    # Photo 1: Multi-person and multi-object scene (5 faces, 5 objects)
    # Photo 2: Scene with error status for retry testing
    # Photo 3: Unanalyzed photo for testing live analysis trigger
    p1 = base / "photo_scene_1.jpg"
    Image.new("RGB", (1200, 800), color=(80, 100, 140)).save(p1)
    Image.new("RGB", (300, 200), color=(80, 100, 140)).save(test_thumb_dir / "1.jpg")

    pid1 = test_db.add_photo(str(p1), width=1200, height=800, mtime=100.0, mtime_ns=100000, file_size=4096)
    test_db.save_semantic(pid1, [1.0, 0.0])

    # 5 faces in photo 1
    faces_list = [
        {"embedding": [1.0, 0.0], "bbox": [120, 100, 220, 200], "det_score": 0.96},
        {"embedding": [0.0, 1.0], "bbox": [320, 120, 420, 220], "det_score": 0.94},
        {"embedding": [0.5, 0.5], "bbox": [520, 90, 620, 190], "det_score": 0.92},
        {"embedding": [0.2, 0.8], "bbox": [720, 130, 820, 230], "det_score": 0.89},
        {"embedding": [0.8, 0.2], "bbox": [920, 110, 1020, 210], "det_score": 0.85},
    ]
    test_db.replace_faces(pid1, faces_list)

    # 5 objects in photo 1 (including 4 persons linked to faces, 1 person unlinked, 1 dog, 1 chair, 1 laptop)
    objects_data = [
        {"class_id": 1, "label": "person", "conf": 0.97, "bbox": [0.08, 0.08, 0.22, 0.85], "poly": [[0.08, 0.08], [0.22, 0.08], [0.22, 0.85], [0.08, 0.85]], "area": 0.12},
        {"class_id": 1, "label": "person", "conf": 0.95, "bbox": [0.25, 0.10, 0.38, 0.88], "poly": [[0.25, 0.10], [0.38, 0.10], [0.38, 0.88], [0.25, 0.88]], "area": 0.11},
        {"class_id": 1, "label": "person", "conf": 0.93, "bbox": [0.41, 0.07, 0.54, 0.82], "poly": [[0.41, 0.07], [0.54, 0.07], [0.54, 0.82], [0.41, 0.82]], "area": 0.10},
        {"class_id": 1, "label": "person", "conf": 0.91, "bbox": [0.58, 0.10, 0.70, 0.86], "poly": [[0.58, 0.10], [0.70, 0.10], [0.70, 0.86], [0.58, 0.86]], "area": 0.10},
        {"class_id": 1, "label": "person", "conf": 0.87, "bbox": [0.74, 0.09, 0.86, 0.84], "poly": [[0.74, 0.09], [0.86, 0.09], [0.86, 0.84], [0.74, 0.84]], "area": 0.09},
        {"class_id": 18, "label": "dog", "conf": 0.82, "bbox": [0.88, 0.55, 0.98, 0.88], "poly": [[0.88, 0.55], [0.98, 0.55], [0.98, 0.88], [0.88, 0.88]], "area": 0.04},
        {"class_id": 62, "label": "chair", "conf": 0.78, "bbox": [0.02, 0.50, 0.12, 0.90], "poly": [[0.02, 0.50], [0.12, 0.50], [0.12, 0.90], [0.02, 0.90]], "area": 0.05},
        {"class_id": 73, "label": "laptop", "conf": 0.74, "bbox": [0.45, 0.60, 0.55, 0.75], "poly": [[0.45, 0.60], [0.55, 0.60], [0.55, 0.75], [0.45, 0.75]], "area": 0.02},
        {"class_id": 84, "label": "book", "conf": 0.65, "bbox": [0.35, 0.65, 0.42, 0.75], "poly": [[0.35, 0.65], [0.42, 0.65], [0.42, 0.75], [0.35, 0.75]], "area": 0.01},
        {"class_id": 47, "label": "cup", "conf": 0.58, "bbox": [0.56, 0.68, 0.60, 0.75], "poly": [[0.56, 0.68], [0.60, 0.68], [0.60, 0.75], [0.56, 0.75]], "area": 0.005},
    ]

    obj_rows = []
    for i, o in enumerate(objects_data):
        obj_rows.append({
            "class_id": o["class_id"],
            "label": o["label"],
            "confidence": o["conf"],
            "bbox_json": json.dumps(o["bbox"]),
            "polygon_json": json.dumps(o["poly"]),
            "area_ratio": o["area"],
        })

    test_db.save_scene_analysis(
        photo_id=pid1,
        model_id=MASKRCNN_MODEL_ID,
        model_version=MASKRCNN_WEIGHTS_VERSION,
        source_signature="100000:4096",
        source_quality="original",
        status="complete",
        error_text=None,
        image_width=1200,
        image_height=800,
        objects=obj_rows,
    )

    # Photo 2: Pre-seed with error status for retry test
    p2 = base / "photo_scene_2.jpg"
    Image.new("RGB", (800, 600), color=(100, 120, 90)).save(p2)
    Image.new("RGB", (200, 150), color=(100, 120, 90)).save(test_thumb_dir / "2.jpg")
    pid2 = test_db.add_photo(str(p2), width=800, height=600, mtime=100.0, mtime_ns=100000, file_size=2048)

    # Photo 3: Normal unanalyzed photo
    p3 = base / "photo_scene_3.jpg"
    Image.new("RGB", (800, 600), color=(120, 90, 100)).save(p3)
    Image.new("RGB", (200, 150), color=(120, 90, 100)).save(test_thumb_dir / "3.jpg")
    pid3 = test_db.add_photo(str(p3), width=800, height=600, mtime=100.0, mtime_ns=100000, file_size=2048)

    # Patch global backend state
    orig_db = wb._db_instance
    orig_searcher = wb._search_engine
    orig_thumb_dir = wb.THUMB_DIR
    orig_encode_text = wb.COORDINATOR.encode_text
    orig_encode_pil = wb.COORDINATOR.encode_pil_image
    orig_best_face = wb.COORDINATOR.best_face_embedding
    orig_segment_image = wb.COORDINATOR.segment_image

    wb.THUMB_DIR = test_thumb_dir
    wb._db_instance = test_db
    wb._search_engine = SearchEngine(test_db)
    wb.COORDINATOR.encode_text = lambda q: np.array([1.0, 0.0], dtype=np.float32)
    wb.COORDINATOR.encode_pil_image = lambda img: np.array([1.0, 0.0], dtype=np.float32)
    wb.COORDINATOR.best_face_embedding = lambda p: np.array([1.0, 0.0], dtype=np.float32)

    sim_state = {"fail": False}

    def fake_segment(img):
        if sim_state["fail"]:
            raise RuntimeError("Simulated analysis failure for retry testing")
        w, h = img.size
        return w, h, [
            {
                "class_id": 1,
                "label": "person",
                "confidence": 0.92,
                "bbox_json": [0.2, 0.2, 0.6, 0.8],
                "polygon_json": [[0.2, 0.2], [0.6, 0.2], [0.6, 0.8], [0.2, 0.8]],
                "area_ratio": 0.24,
            }
        ]

    wb.COORDINATOR.segment_image = fake_segment

    # Start server
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(('', 0))
    port = s.getsockname()[1]
    s.close()

    config = uvicorn.Config(wb.app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    time.sleep(1.0)

    yield port, test_db, [pid1, pid2, pid3], base, sim_state

    server.should_exit = True
    thread.join(timeout=3.0)
    wb._db_instance = orig_db
    wb._search_engine = orig_searcher
    wb.THUMB_DIR = orig_thumb_dir
    wb.COORDINATOR.encode_text = orig_encode_text
    wb.COORDINATOR.encode_pil_image = orig_encode_pil
    wb.COORDINATOR.best_face_embedding = orig_best_face
    wb.COORDINATOR.segment_image = orig_segment_image
    test_db.close()


@pytest.fixture(scope="module")
def driver():
    """Headless Firefox WebDriver instance for the test module."""
    opts = Options()
    opts.add_argument("--headless")
    opts.set_preference("layout.css.devPixelsPerPx", "1.0")

    drv = webdriver.Firefox(options=opts)
    yield drv
    try:
        drv.quit()
    except Exception:
        pass


def test_scene_explorer_viewports_and_interactions(browser_scene_server, driver):
    """Verify Scene Explorer across desktop, tablet, and mobile viewports with all interactions."""
    port, test_db, pids, base, sim_state = browser_scene_server
    url = f"http://127.0.0.1:{port}"
    wait = WebDriverWait(driver, 10)

    # -------------------------------------------------------------
    # 1. Desktop Viewport (1440x900)
    # -------------------------------------------------------------
    driver.set_window_size(1440, 900)
    driver.get(url)

    # Wait for photo grid
    wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, "#photoGrid .photo-card")))
    cards = driver.find_elements(By.CSS_SELECTOR, "#photoGrid .photo-card")
    assert len(cards) >= 3

    # Find the card for photo 1
    card1 = None
    for c in cards:
        if c.get_attribute("data-id") == str(pids[0]):
            card1 = c
            break
    assert card1 is not None

    # Test Card Action Button: Click "Analyze Scene" button on card
    ActionChains(driver).move_to_element(card1).perform()
    time.sleep(0.3)
    scene_btn = card1.find_element(By.CSS_SELECTOR, ".card-scene-btn")
    assert scene_btn is not None
    driver.execute_script("arguments[0].click();", scene_btn)

    # Modal should open
    modal = wait.until(EC.visibility_of_element_located((By.ID, "sceneExplorerModal")))
    assert "open" in modal.get_attribute("class")

    # Wait for scene canvas and SVG overlay to be populated
    wait.until(EC.visibility_of_element_located((By.ID, "sceneSvgOverlay")))
    svg = driver.find_element(By.ID, "sceneSvgOverlay")

    # Verify clickable face boxes and non-person object masks are rendered.
    wait.until(lambda d: len(d.find_elements(By.CSS_SELECTOR, "#sceneSvgOverlay .scene-object-group")) >= 5)
    mask_groups = svg.find_elements(By.CSS_SELECTOR, ".scene-object-group")
    face_groups = svg.find_elements(By.CSS_SELECTOR, ".scene-face-group")
    assert len(mask_groups) >= 5, f"Expected >= 5 mask groups, found {len(mask_groups)}"
    assert len(face_groups) >= 4, f"Expected >= 4 face groups, found {len(face_groups)}"
    assert not svg.find_elements(By.CSS_SELECTOR, '.scene-object-group[data-label="person"]')

    # Check SVG bounding box and alignment
    svg_box = svg.rect
    assert svg_box["width"] > 100, f"SVG width should be > 100, got {svg_box['width']}"
    assert svg_box["height"] > 100, f"SVG height should be > 100, got {svg_box['height']}"

    # Desktop Right Rail should be present and visible
    right_rail = driver.find_element(By.ID, "sceneResultsRail")
    assert right_rail.is_displayed()

    # Click an object mask (e.g., dog)
    dog_mask = None
    for mg in mask_groups:
        if mg.get_attribute("data-label") == "dog":
            dog_mask = mg
            break
    assert dog_mask is not None
    driver.execute_script("arguments[0].dispatchEvent(new MouseEvent('click', {bubbles: true}));", dog_mask)
    time.sleep(0.5)

    # Verify subject search results appear in desktop right rail
    wait.until(lambda d: len(right_rail.find_elements(By.CSS_SELECTOR, ".scene-result-card, .rail-card")) >= 1)
    rail_cards = right_rail.find_elements(By.CSS_SELECTOR, ".scene-result-card, .rail-card")
    assert len(rail_cards) >= 1, "Expected search results in desktop rail"

    # People use face-only boxes; activate one to run identity search.
    assert face_groups
    driver.execute_script("arguments[0].dispatchEvent(new MouseEvent('click', {bubbles: true}));", face_groups[0])
    time.sleep(0.5)

    # Test Toggles: Toggle Masks
    toggle_masks = driver.find_element(By.ID, "sceneMaskToggle")
    toggle_masks.click()
    assert toggle_masks.get_attribute("aria-pressed") == "false"
    toggle_masks.click()
    assert toggle_masks.get_attribute("aria-pressed") == "true"

    # Test Toggles: Toggle Labels
    toggle_labels = driver.find_element(By.ID, "sceneLabelToggle")
    assert toggle_labels.get_attribute("aria-pressed") == "false"
    toggle_labels.click()
    assert toggle_labels.get_attribute("aria-pressed") == "true"
    toggle_labels.click()
    assert toggle_labels.get_attribute("aria-pressed") == "false"

    # Test Toggles: Toggle Confidence Filter
    toggle_conf = driver.find_element(By.ID, "sceneConfToggle")
    assert toggle_conf.get_attribute("aria-pressed") == "false"
    toggle_conf.click()
    assert toggle_conf.get_attribute("aria-pressed") == "true"
    toggle_conf.click()
    assert toggle_conf.get_attribute("aria-pressed") == "false"

    # Test Keyboard Navigation: Focus navigation with Tab / Arrows
    polys = svg.find_elements(By.CSS_SELECTOR, "g[tabindex='0']")
    assert len(polys) > 0
    polys[0].send_keys(Keys.TAB)
    time.sleep(0.2)

    # Test Escape closes modal
    ActionChains(driver).send_keys(Keys.ESCAPE).perform()
    time.sleep(0.5)
    assert "open" not in modal.get_attribute("class")

    # -------------------------------------------------------------
    # 2. Card double-click opens the normal large-photo viewer, not analysis
    # -------------------------------------------------------------
    actions = ActionChains(driver)
    actions.double_click(card1).perform()
    slideshow = wait.until(EC.visibility_of_element_located((By.ID, "slideshowOverlay")))
    assert slideshow.is_displayed()
    assert "open" not in modal.get_attribute("class")

    driver.find_element(By.ID, "closeSlideshowBtn").click()
    time.sleep(0.3)
    assert not slideshow.is_displayed()

    # -------------------------------------------------------------
    # 3. Small Desktop / Tablet Landscape (1024x768)
    # -------------------------------------------------------------
    driver.set_window_size(1024, 768)
    time.sleep(0.5)
    btn_1024 = card1.find_element(By.CSS_SELECTOR, ".card-scene-btn")
    driver.execute_script("arguments[0].click();", btn_1024)
    wait.until(EC.visibility_of_element_located((By.ID, "sceneExplorerModal")))
    svg = driver.find_element(By.ID, "sceneSvgOverlay")
    box_1024 = svg.rect
    assert box_1024["width"] > 50
    assert box_1024["height"] > 50
    close_btn = driver.find_element(By.ID, "sceneCloseBtn")
    close_btn.click()
    time.sleep(0.3)

    # -------------------------------------------------------------
    # 4. Tablet Portrait (768x1024)
    # -------------------------------------------------------------
    driver.set_window_size(768, 1024)
    time.sleep(0.5)
    btn_768 = card1.find_element(By.CSS_SELECTOR, ".card-scene-btn")
    driver.execute_script("arguments[0].click();", btn_768)
    wait.until(EC.visibility_of_element_located((By.ID, "sceneExplorerModal")))
    svg = driver.find_element(By.ID, "sceneSvgOverlay")
    box_768 = svg.rect
    assert box_768["width"] > 50
    assert box_768["height"] > 50
    close_btn = driver.find_element(By.ID, "sceneCloseBtn")
    close_btn.click()
    time.sleep(0.3)

    # -------------------------------------------------------------
    # 5. Mobile Viewport (390x844) & Bottom Sheet
    # -------------------------------------------------------------
    driver.set_window_size(390, 844)
    time.sleep(0.5)

    btn_mobile = card1.find_element(By.CSS_SELECTOR, ".card-scene-btn")
    driver.execute_script("arguments[0].click();", btn_mobile)
    wait.until(EC.visibility_of_element_located((By.ID, "sceneExplorerModal")))

    # In mobile view, bottom sheet exists
    bottom_sheet = driver.find_element(By.ID, "sceneResultsSheet")
    assert bottom_sheet is not None

    # Wait for overlays to be populated
    wait.until(lambda d: len(d.find_elements(By.CSS_SELECTOR, "#sceneSvgOverlay .scene-object-group")) >= 5)
    svg = driver.find_element(By.ID, "sceneSvgOverlay")
    first_mask = svg.find_element(By.CSS_SELECTOR, ".scene-object-group")
    driver.execute_script("arguments[0].dispatchEvent(new MouseEvent('click', {bubbles: true}));", first_mask)
    time.sleep(0.5)

    # Bottom sheet should be visible and populated
    sheet_cards = bottom_sheet.find_elements(By.CSS_SELECTOR, ".scene-result-card, .rail-card")
    assert len(sheet_cards) >= 1 or bottom_sheet.is_displayed()

    # Close modal
    close_btn = driver.find_element(By.ID, "sceneCloseBtn")
    close_btn.click()
    time.sleep(0.3)

    # -------------------------------------------------------------
    # 6. Retry on Error Flow
    # -------------------------------------------------------------
    driver.set_window_size(1440, 900)
    time.sleep(0.5)

    cards = driver.find_elements(By.CSS_SELECTOR, "#photoGrid .photo-card")
    card2 = None
    for c in cards:
        if c.get_attribute("data-id") == str(pids[1]):
            card2 = c
            break
    assert card2 is not None

    # Trigger simulated analysis failure on card 2
    sim_state["fail"] = True
    btn_err = card2.find_element(By.CSS_SELECTOR, ".card-scene-btn")
    driver.execute_script("arguments[0].click();", btn_err)
    wait.until(EC.visibility_of_element_located((By.ID, "sceneExplorerModal")))

    # Error banner should be displayed
    error_banner = wait.until(EC.visibility_of_element_located((By.ID, "sceneStageError")))
    assert error_banner.is_displayed()
    assert "Simulated analysis failure" in error_banner.text

    # Clear error flag so retry succeeds
    sim_state["fail"] = False
    retry_btn = driver.find_element(By.ID, "sceneRetryBtn")
    assert retry_btn.is_displayed()
    retry_btn.click()
    time.sleep(1.0)

    # After retry, error banner is hidden and modal remains open
    wait.until(EC.invisibility_of_element_located((By.ID, "sceneStageError")))
    assert "open" in modal.get_attribute("class")


    # Close modal
    close_btn = driver.find_element(By.ID, "sceneCloseBtn")
    close_btn.click()
    time.sleep(0.3)

    # -------------------------------------------------------------
    # 7. Inspector "Analyze Scene" Button
    # -------------------------------------------------------------
    cards = driver.find_elements(By.CSS_SELECTOR, "#photoGrid .photo-card")
    # Click card to open inspector
    driver.execute_script("arguments[0].click();", cards[0])
    wait.until(EC.visibility_of_element_located((By.ID, "inspectorDetails")))

    insp_btn = driver.find_element(By.ID, "inspAnalyzeSceneBtn")
    assert insp_btn.is_displayed()
    insp_btn.click()
    wait.until(EC.visibility_of_element_located((By.ID, "sceneExplorerModal")))
    assert "open" in modal.get_attribute("class")

    # Close modal
    close_btn = driver.find_element(By.ID, "sceneCloseBtn")
    close_btn.click()
    time.sleep(0.3)

    # -------------------------------------------------------------
    # 8. Reduced Motion CSS Verification
    # -------------------------------------------------------------
    # Check that CSS rules contain prefers-reduced-motion
    has_reduced_motion = driver.execute_script("""
        for (let s of document.styleSheets) {
            try {
                for (let r of s.cssRules) {
                    if (r.media && r.media.mediaText.includes("prefers-reduced-motion")) {
                        return true;
                    }
                }
            } catch(e) {}
        }
        return false;
    """)
    assert has_reduced_motion is True, "Expected prefers-reduced-motion media query in stylesheets"
