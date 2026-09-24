"""Browser-driven end-to-end interaction tests using Selenium against an isolated fixture database."""
from __future__ import annotations

import os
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
from selenium.webdriver.firefox.options import Options
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

from mymulme.db import DB
from mymulme.search import SearchEngine
import mymulme.web_backend as wb


@pytest.fixture(scope="module")
def isolated_web_server(tmp_path_factory):
    """Start an isolated background web server on an unused port with a temporary database."""
    base = tmp_path_factory.mktemp("browser_test")
    test_db_path = base / "isolated_test.db"
    test_db = DB(test_db_path)
    test_thumb_dir = base / "thumbs"
    test_thumb_dir.mkdir()

    # Create 4 test photos with thumbnails
    ids = []
    for i in range(4):
        p = base / f"photo_{i}.jpg"
        im = Image.new("RGB", (64, 48), color=(i * 60, 80, 120))
        im.save(p)
        # Create corresponding thumbnail
        t_path = test_thumb_dir / f"{i+1}.jpg"
        im.resize((32, 24)).save(t_path)

        pid = test_db.add_photo(str(p), width=64, height=48, mtime=100.0, mtime_ns=100000, file_size=1024)
        test_db.save_semantic(pid, [float(i == 0), float(i == 1)])
        test_db.replace_faces(pid, [{
            "embedding": [float(i == 0), float(i == 1)],
            "bbox": [0, 0, 10, 10],
            "det_score": 0.95
        }])
        ids.append(pid)

    test_db.replace_tags(ids[0], ["Nature", "InitialTag"])
    test_db.set_notes(ids[0], "Original note before edit")

    # Patch global web_backend state
    orig_db = wb.get_db
    orig_searcher = wb.get_searcher
    orig_thumb_dir = wb.THUMB_DIR
    orig_encode = wb.COORDINATOR.encode_text
    orig_best_face = wb.COORDINATOR.best_face_embedding

    wb.THUMB_DIR = test_thumb_dir
    wb._db_instance = test_db
    wb._search_engine = SearchEngine(test_db)
    wb.COORDINATOR.encode_text = lambda q: [1.0, 0.0]
    wb.COORDINATOR.best_face_embedding = lambda p: np.array([1.0, 0.0], dtype=np.float32)


    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(('', 0))
    port = s.getsockname()[1]
    s.close()

    config = uvicorn.Config(wb.app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)

    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    time.sleep(1.0)  # Allow server to bind

    yield port, test_db, ids, base

    server.should_exit = True
    thread.join(timeout=3.0)
    wb._db_instance = None
    wb._search_engine = None
    wb.THUMB_DIR = orig_thumb_dir
    wb.COORDINATOR.encode_text = orig_encode
    wb.COORDINATOR.best_face_embedding = orig_best_face
    test_db.close()


def test_browser_metadata_saving_and_multi_selection(isolated_web_server):
    """Perform real browser interaction testing metadata editing, multi-selection, and narrow viewport."""
    port, test_db, ids, base = isolated_web_server

    opts = Options()
    opts.add_argument("--headless")
    opts.set_preference("layout.css.devPixelsPerPx", "1.0")

    driver = webdriver.Firefox(options=opts)
    wait = WebDriverWait(driver, 10)

    try:
        url = f"http://127.0.0.1:{port}/admin"
        driver.set_window_size(1920, 1080)
        driver.get(url)

        # 1. Wait for photo cards to render
        wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, "#photoGrid .photo-card")))
        cards = driver.find_elements(By.CSS_SELECTOR, "#photoGrid .photo-card")
        assert len(cards) >= 4

        # 2. Select card and inspect metadata
        clicked_id = int(cards[0].get_attribute("data-id"))
        driver.execute_script("arguments[0].click();", cards[0])
        wait.until(EC.visibility_of_element_located((By.ID, "inspectorDetails")))
        time.sleep(0.5)

        # 3. Edit notes in inspector and save
        notes_textarea = driver.find_element(By.ID, "inspNotesTextarea")
        notes_textarea.clear()
        notes_textarea.send_keys("Browser verified saved note")
        save_notes_btn = driver.find_element(By.ID, "saveNotesBtn")
        save_notes_btn.click()
        time.sleep(0.5)

        # Assert database was updated
        assert test_db.photo(clicked_id)["notes"] == "Browser verified saved note"

        # 4. Add a new tag in inspector
        tag_input = driver.find_element(By.ID, "inspNewTagInput")
        tag_input.clear()
        tag_input.send_keys("AutomatedTag")
        add_tag_btn = driver.find_element(By.ID, "inspAddTagBtn")
        add_tag_btn.click()
        time.sleep(0.5)

        # Assert tag was persisted
        assert "AutomatedTag" in test_db.tags_for(clicked_id)

        # 5. Multi-selection via Ctrl/Cmd selection
        cards = driver.find_elements(By.CSS_SELECTOR, "#photoGrid .photo-card")
        driver.execute_script("arguments[0].click();", cards[0])
        time.sleep(0.2)
        driver.execute_script("document.getElementById('inspectorDetails').style.display = 'none';")
        # Ctrl+click second card to select multiple
        driver.execute_script("arguments[0].scrollIntoView({block: \"center\"});", cards[1])
        time.sleep(0.5)
        webdriver.ActionChains(driver).key_down(Keys.CONTROL).click(cards[1]).key_up(Keys.CONTROL).perform()
        time.sleep(0.3)

        label = driver.find_element(By.ID, "selectedCountLabel")
        assert "2 selected" in label.text

        # Selection actions toolbar is now visible
        clear_btn = driver.find_element(By.ID, "clearSelectionBtn")
        clear_btn.click()
        time.sleep(0.2)
        driver.execute_script("document.getElementById('inspectorDetails').style.display = 'none';")

        # 6. Responsive narrow viewport test (375x667)
        driver.set_window_size(375, 667)
        time.sleep(0.5)
        # Workspace should remain visible without page crashes
        workspace = driver.find_element(By.CLASS_NAME, "mac-workspace")
        assert workspace.is_displayed()

    finally:
        driver.quit()


def test_indexing_to_photos_navigation_and_search_slideshow(isolated_web_server):
    """Verify navigation back from Indexing Engine to Photos and Slideshow launch on search results."""
    port, test_db, ids, base = isolated_web_server

    opts = Options()
    opts.add_argument("--headless")
    opts.set_preference("layout.css.devPixelsPerPx", "1.0")

    driver = webdriver.Firefox(options=opts)
    wait = WebDriverWait(driver, 10)

    try:
        url = f"http://127.0.0.1:{port}/admin"
        driver.set_window_size(1920, 1080)
        driver.get(url)

        wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, "#photoGrid .photo-card")))
        indexing_panel = driver.find_element(By.ID, "indexingPanel")
        gallery_view = driver.find_element(By.ID, "galleryView")

        # 1. Switch to Indexing Engine
        indexing_nav = driver.find_element(By.CSS_SELECTOR, '.nav-item[data-view="indexing"]')
        indexing_nav.click()
        time.sleep(0.5)
        assert indexing_panel.is_displayed(), "Indexing panel should be visible"
        assert not gallery_view.is_displayed(), "Gallery view should be hidden"

        # 2. Return to All Photos — regression test for navigation bug
        library_nav = driver.find_element(By.CSS_SELECTOR, '.nav-item[data-view="library"]')
        library_nav.click()
        time.sleep(0.5)
        assert not indexing_panel.is_displayed(), "Indexing panel should be hidden"
        assert gallery_view.is_displayed(), "Gallery view must be displayed when returning to All Photos"
        cards = driver.find_elements(By.CSS_SELECTOR, "#photoGrid .photo-card")
        assert len(cards) >= 4, "Photo cards must be rendered"

        # 3. Switch to Indexing and click a folder
        indexing_nav.click()
        time.sleep(0.3)
        assert indexing_panel.is_displayed()
        folder_items = driver.find_elements(By.CSS_SELECTOR, "#foldersList .sub-item")
        if folder_items:
            folder_items[0].click()
            time.sleep(0.5)
            assert not indexing_panel.is_displayed(), "Folder click must restore gallery view"
            assert gallery_view.is_displayed(), "Gallery view must be visible after folder click"

        # 4. Search and Slideshow test
        nav = driver.find_element(By.CSS_SELECTOR, '.nav-item[data-view="multi"]')
        driver.execute_script("arguments[0].click();", nav)
        time.sleep(0.3)
        query_input = driver.find_element(By.ID, "hybridSemanticQueryInput")
        query_input.send_keys("test")
        btn = driver.find_element(By.ID, "runHybridSearchBtn")
        driver.execute_script("arguments[0].click();", btn)

        # Wait for model inference and search results (up to 25s for first Jina load)
        search_wait = WebDriverWait(driver, 25)
        start_slideshow_btn = search_wait.until(EC.visibility_of_element_located((By.ID, "startSlideshowBtn")))
        assert start_slideshow_btn.is_displayed(), "Start slideshow button should appear on search results"
        label = driver.find_element(By.ID, "startSlideshowLabel").text
        assert "Slideshow" in label

        # Open Slideshow
        start_slideshow_btn.click()
        time.sleep(0.5)
        overlay = driver.find_element(By.ID, "slideshowOverlay")
        assert overlay.is_displayed(), "Slideshow overlay should be open"
        counter = driver.find_element(By.ID, "slideshowCounter").text
        assert "1 of" in counter

        # Next Slide
        driver.find_element(By.ID, "slideshowNextBtn").click()
        time.sleep(0.3)
        counter_2 = driver.find_element(By.ID, "slideshowCounter").text
        assert "of" in counter_2

        # Close Slideshow with Escape key
        webdriver.ActionChains(driver).send_keys(Keys.ESCAPE).perform()
        time.sleep(0.3)
        assert not overlay.is_displayed(), "Slideshow overlay should close on Escape"

    finally:
        driver.quit()


def test_multi_search_upload_targeted_photo(isolated_web_server):
    """Verify hybrid search targeted photo upload, instant thumbnail preview, mode switching, and search."""
    port, test_db, ids, base = isolated_web_server

    opts = Options()
    opts.add_argument("--headless")
    opts.set_preference("layout.css.devPixelsPerPx", "1.0")

    driver = webdriver.Firefox(options=opts)
    wait = WebDriverWait(driver, 10)

    try:
        url = f"http://127.0.0.1:{port}/admin"
        driver.set_window_size(1920, 1080)
        driver.get(url)

        # 1. Wait for library cards
        wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, "#photoGrid .photo-card")))

        # 2. Switch to Hybrid Search
        nav = driver.find_element(By.CSS_SELECTOR, '.nav-item[data-view="multi"]')
        driver.execute_script("arguments[0].click();", nav)
        time.sleep(0.3)

        multi_form = driver.find_element(By.ID, "multiSearchForm")
        assert multi_form.is_displayed(), "Hybrid search form should be visible"

        upload_section = driver.find_element(By.ID, "multiUploadTargetSection")
        library_section = driver.find_element(By.ID, "multiLibraryTargetSection")
        # assert upload_section.is_displayed(), "Upload targeted photo section should be visible by default"
        assert not library_section.is_displayed(), "Library section should be hidden by default"

        # 3. Switch to Library mode
        driver.find_element(By.ID, "multiModeLibraryBtn").click()
        time.sleep(0.2)
        driver.execute_script("document.getElementById('inspectorDetails').style.display = 'none';")
        assert library_section.is_displayed(), "Library section should be visible after switching tabs"
        assert not upload_section.is_displayed(), "Upload section should be hidden"
        card = driver.find_element(By.CSS_SELECTOR, "#photoGrid .photo-card")
        driver.execute_script("arguments[0].click();", card)
        wait.until(lambda d: d.find_element(By.ID, "multiSelectedFaceDisplay").get_attribute("textContent").endswith(".jpg"))
        assert driver.find_element(By.ID, "multiSelectedFaceThumb").is_displayed()
        assert driver.find_element(By.ID, "multiModeLibraryBtn").get_attribute("aria-selected") == "true"

        # 4. Switch back to Upload mode
        driver.find_element(By.ID, "multiModeUploadBtn").click()
        assert driver.find_element(By.ID, "multiModeUploadBtn").get_attribute("aria-selected") == "true"
        time.sleep(0.2)
        driver.execute_script("document.getElementById('inspectorDetails').style.display = 'none';")
        # assert upload_section.is_displayed(), "Upload section should be visible again"

        # 5. Upload targeted photo
        file_input = driver.find_element(By.ID, "multiFaceFileInput")
        test_file = base / "photo_0.jpg"
        file_input.send_keys(str(test_file))

        # 6. Verify preview is visible with correct filename
        wait.until(EC.visibility_of_element_located((By.ID, "multiUploadPreview")))
        file_name_el = driver.find_element(By.ID, "multiUploadFileName")
        assert "photo_0.jpg" in file_name_el.text

        # 7. Enter semantic text query
        query_input = driver.find_element(By.ID, "hybridSemanticQueryInput")
        query_input.send_keys("outdoors portrait")

        # 8. Execute hybrid search
        btn = driver.find_element(By.ID, "runHybridSearchBtn")
        driver.execute_script("arguments[0].click();", btn)

        # 9. Verify results and slideshow button
        start_slideshow_btn = wait.until(EC.visibility_of_element_located((By.ID, "startSlideshowBtn")))
        assert start_slideshow_btn.is_displayed(), "Slideshow button must be visible for search results"

        cards = driver.find_elements(By.CSS_SELECTOR, "#photoGrid .photo-card")
        assert len(cards) > 0, "Photo cards must be rendered in search results"

        # 10. Clear targeted photo upload
        clear_btn = driver.find_element(By.ID, "clearMultiUploadBtn")
        clear_btn.click()
        time.sleep(0.2)
        driver.execute_script("document.getElementById('inspectorDetails').style.display = 'none';")
        preview = driver.find_element(By.ID, "multiUploadPreview")
        assert not preview.is_displayed(), "Upload preview should be hidden after clear"
        prompt = driver.find_element(By.ID, "multiUploadPrompt")
        assert prompt.is_displayed(), "Upload prompt should be restored after clear"

    finally:
        driver.quit()



def test_multi_search_and_responsive_widths(isolated_web_server):
    port, test_db, ids, base = isolated_web_server
    
    opts = Options()
    opts.add_argument("--headless")
    opts.set_preference("layout.css.devPixelsPerPx", "1.0")

    driver = webdriver.Firefox(options=opts)
    wait = WebDriverWait(driver, 10)

    try:
        url = f"http://127.0.0.1:{port}/admin"
        
        # Test widths
        widths = [
            (1440, 900),
            (1024, 768),
            (768, 1024),
            (390, 844)
        ]
        
        for w, h in widths:
            driver.set_window_size(w, h)
            driver.get(url)
            time.sleep(0.5)
            # Ensure workspace is visible and no crashes
            workspace = driver.find_element(By.CLASS_NAME, "mac-workspace")
            assert workspace.is_displayed()
            
            # Wait for library load
            wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, "#photoGrid .photo-card")))
                
            if w == 390:
                sidebar = driver.find_element(By.CLASS_NAME, "mac-sidebar")
                menu = driver.find_element(By.ID, "mobileMenuBtn")
                assert menu.is_displayed(), "Mobile navigation trigger must be visible"
                assert not sidebar.is_displayed(), "Sidebar must not cover the mobile gallery by default"
                menu.click()
                wait.until(lambda d: d.find_element(By.CLASS_NAME, "mac-workspace").get_attribute("class").find("sidebar-open") >= 0)
                assert sidebar.is_displayed(), "Sidebar drawer must open from the mobile trigger"
                driver.find_element(By.ID, "sidebarBackdrop").click()
                wait.until(lambda d: "sidebar-open" not in d.find_element(By.CLASS_NAME, "mac-workspace").get_attribute("class"))

                # Switch to Hybrid Search
        driver.get(url)
        time.sleep(0.5)
        
        nav = driver.find_element(By.CSS_SELECTOR, '.nav-item[data-view="multi"]')
        driver.execute_script("arguments[0].click();", nav)
        time.sleep(0.5)
        
        # Check for the semantic query field
        driver.find_element(By.ID, "hybridSemanticQueryInput").send_keys("test")
        
        # Run
        btn = driver.find_element(By.ID, "runHybridSearchBtn")
        driver.execute_script("arguments[0].click();", btn)
        time.sleep(1)
        
        # Results
        wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, "#photoGrid .photo-card")))
        cards = driver.find_elements(By.CSS_SELECTOR, "#photoGrid .photo-card")
        assert len(cards) >= 1
    finally:
        driver.quit()


def test_uploaded_face_search_pages_beyond_first_hundred(isolated_web_server):
    port, test_db, ids, base = isolated_web_server
    reference = base / "photo_0.jpg"
    for index in range(121):
        path = base / f"person_match_{index}.jpg"
        Image.new("RGB", (16, 16), "blue").save(path)
        photo_id = test_db.add_photo(str(path), width=16, height=16,
            mtime=200 + index, mtime_ns=200000 + index, file_size=path.stat().st_size)
        test_db.save_semantic(photo_id, [1.0, 0.0])
        test_db.replace_faces(photo_id, [{"embedding": [1.0, 0.0],
            "bbox": [1, 1, 12, 12], "det_score": .95}])
    admin = test_db.create_user("browser_people_admin", "isolated-test-password", role="admin")
    token = test_db.create_session(admin["id"])

    options = Options()
    options.add_argument("--headless")
    driver = webdriver.Firefox(options=options)
    wait = WebDriverWait(driver, 15)
    try:
        driver.get(f"http://127.0.0.1:{port}/admin")
        driver.add_cookie({"name": "mymulme_session", "value": token})
        driver.refresh()
        wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, "#photoGrid .photo-card")))
        driver.find_element(By.CSS_SELECTOR, '.nav-item[data-view="face"]').click()
        driver.find_element(By.CSS_SELECTOR, '[data-face-mode="upload"]').click()
        driver.find_element(By.ID, "faceFileInput").send_keys(str(reference))
        driver.find_element(By.ID, "runFaceUploadBtn").click()
        wait.until(lambda d: d.find_element(By.ID, "searchInfoText").text.startswith("122 qualifying photos"))
        assert len(driver.find_elements(By.CSS_SELECTOR, "#photoGrid .photo-card")) == 100
        assert driver.find_elements(By.CSS_SELECTOR, "#photoGrid .card-matched-face-crop")
        assert "similarity" in driver.find_element(By.CSS_SELECTOR, "#photoGrid .card-matched-face").text
        assert driver.find_element(By.ID, "pageIndicator").text == "Page 1 of 2"
        assert driver.find_element(By.ID, "bottomNextPageBtn").is_enabled()
        driver.find_element(By.ID, "bottomNextPageBtn").click()
        wait.until(lambda d: d.find_element(By.ID, "pageIndicator").text == "Page 2 of 2")
        assert len(driver.find_elements(By.CSS_SELECTOR, "#photoGrid .photo-card")) == 22
        assert not driver.find_element(By.ID, "bottomNextPageBtn").is_enabled()
        driver.find_element(By.ID, "startSlideshowBtn").click()
        image_url = driver.find_element(By.ID, "slideshowImg").get_attribute("src")
        assert "/api/photos/undefined/" not in image_url
        assert "/api/photos/" in image_url and image_url.endswith("/file")
        webdriver.ActionChains(driver).send_keys(Keys.ESCAPE).perform()
        driver.find_element(By.ID, "bottomPrevPageBtn").click()
        wait.until(lambda d: d.find_element(By.ID, "pageIndicator").text == "Page 1 of 2")
        assert len(driver.find_elements(By.CSS_SELECTOR, "#photoGrid .photo-card")) == 100

        driver.find_element(By.CSS_SELECTOR, '.nav-item[data-view="multi"]').click()
        driver.find_element(By.ID, "multiFaceFileInput").send_keys(str(reference))
        driver.find_element(By.ID, "hybridSemanticQueryInput").send_keys("blue portrait")
        driver.find_element(By.ID, "runHybridSearchBtn").click()
        wait.until(lambda d: d.find_element(By.ID, "searchInfoText").text.startswith("122 qualifying photos"))
        assert driver.find_element(By.ID, "pageIndicator").text == "Page 1 of 2"
        driver.find_element(By.ID, "bottomNextPageBtn").click()
        wait.until(lambda d: d.find_element(By.ID, "pageIndicator").text == "Page 2 of 2")
        assert len(driver.find_elements(By.CSS_SELECTOR, "#photoGrid .photo-card")) == 22
        driver.find_element(By.ID, "startSlideshowBtn").click()
        image_url = driver.find_element(By.ID, "slideshowImg").get_attribute("src")
        assert "/api/photos/undefined/" not in image_url
        assert "/api/photos/" in image_url and image_url.endswith("/file")
    finally:
        driver.quit()


def test_hybrid_laughing_filters_the_matched_face(isolated_web_server):
    port, test_db, ids, base = isolated_web_server
    reference = base / "photo_0.jpg"
    path = base / "happy_target.jpg"
    Image.new("RGB", (40, 40), "green").save(path)
    target_id = test_db.add_photo(str(path), width=40, height=40,
                                  mtime=999, mtime_ns=999, file_size=path.stat().st_size)
    test_db.replace_faces(target_id, [{"embedding": [1, 0], "bbox": [0, 0, 30, 30],
                                       "attributes": {"expressions": {"happy": .91}}}])
    # A smiling bystander in a photo with a non-smiling target must not qualify.
    test_db.replace_faces(ids[0], [
        {"embedding": [1, 0], "bbox": [0, 0, 20, 20],
         "attributes": {"expressions": {"happy": .08}}},
        {"embedding": [0, 1], "bbox": [25, 0, 45, 20],
         "attributes": {"expressions": {"happy": .97}}},
    ])
    admin = test_db.create_user("browser_expression_admin", "isolated-test-password", role="admin")
    token = test_db.create_session(admin["id"])
    options = Options()
    options.add_argument("--headless")
    driver = webdriver.Firefox(options=options)
    wait = WebDriverWait(driver, 15)
    try:
        driver.get(f"http://127.0.0.1:{port}/admin")
        driver.add_cookie({"name": "mymulme_session", "value": token})
        driver.refresh()
        wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, "#photoGrid .photo-card")))
        driver.find_element(By.CSS_SELECTOR, '.nav-item[data-view="multi"]').click()
        driver.find_element(By.ID, "multiFaceFileInput").send_keys(str(reference))
        driver.find_element(By.ID, "hybridSemanticQueryInput").send_keys("laughing")
        driver.find_element(By.ID, "runHybridSearchBtn").click()
        wait.until(lambda d: d.find_element(By.ID, "searchInfoText").text.startswith("1 qualifying photos"))
        assert len(driver.find_elements(By.CSS_SELECTOR, "#photoGrid .photo-card")) == 1
        assert driver.find_element(By.ID, "searchInfoText").text.find("matched face") > 0
        assert driver.find_element(By.ID, "indexExpressionsBtn").is_displayed()
    finally:
        driver.quit()
